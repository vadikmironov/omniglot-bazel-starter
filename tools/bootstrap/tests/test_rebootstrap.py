"""Re-bootstrap behavior — user-managed regions survive a second scaffold.

Scaffolds into a temp dir, simulates a user editing the user-managed region
of a managed dependency file, then scaffolds again into the same dir and
verifies the edit survived while the starter baseline stayed intact.
"""

import contextlib
import hashlib
import io
import json
import os
import shutil
import subprocess
import tempfile
import tomllib
import unittest
from datetime import UTC, datetime
from pathlib import Path

from bootstrap.detect import detect_repo
from bootstrap.manifest import (
    BOOTSTRAP_MARKER_FILE,
    UNVERIFIED,
    BootstrapManifest,
    compute_prune_set,
    file_fingerprint,
    mark_executables,
    load_manifest,
    orphan_status,
    read_bootstrap_inventory,
    read_bootstrap_marker,
    read_bootstrap_orphans,
    resolve_files,
    starter_revision,
    unignored_files,
    write_bootstrap_marker,
)
from bootstrap.processor import has_user_region
from bootstrap.scaffolder import (
    ConfirmOverwrite,
    ScaffoldResult,
    _make_ignore,
    feature_remover_commands,
    prunable_orphans,
    prune_orphans,
    prune_paths,
    scaffold_repo,
)

TEST_REPO_NAME = "rebootstrap_test"

# Source-repo paths of the managed dependency files (relative to repo root).
MANAGED_SOURCE_FILES = [
    "MODULE.bazel",
    ".gitignore",
    ".bazelignore",
    "bazel_downloader.cfg",
    ".bazeliskrc",
    "project.bazelrc",
    ".publish.toml",
    ".clang-tidy",
    "tools/python/pyproject.toml",
    "tools/rust/Cargo.toml",
    "tools/cpp/cpp_3rd_party_dependencies.MODULE.bazel",
    "tools/java/java_segment.MODULE.bazel",
    "pnpm-workspace.yaml",
    "REPO.bazel",
    ".prettierignore",
    "tools/lint/eslint.config.mjs",
]


def _find_source_root() -> Path:
    return Path(__file__).resolve().parents[3]


class _ScaffoldHarness(unittest.TestCase):
    """Shared setup + helpers for scaffolding into throwaway temp dirs."""

    source_root: Path
    manifest: BootstrapManifest

    @classmethod
    def setUpClass(cls) -> None:
        cls.source_root = _find_source_root()
        cls.manifest = load_manifest(cls.source_root / "tools" / "bootstrap" / "bootstrap_manifest.toml")

    def _scaffold_into(
        self,
        target: Path,
        selected: set[str],
        features: set[str] | None = None,
        module_dir: str = "modules",
        confirm: ConfirmOverwrite | None = None,
    ) -> ScaffoldResult:
        features = features or set()
        resolved = resolve_files(self.manifest, selected, features)
        return scaffold_repo(
            confirm=confirm,
            source_root=self.source_root,
            target_path=target,
            repo_name=TEST_REPO_NAME,
            module_dir=module_dir,
            selected_languages=selected,
            selected_features=features,
            manifest=self.manifest,
            resolved=resolved,
        )

    def _fresh_target(self) -> Path:
        tmp = Path(tempfile.mkdtemp(prefix="rebootstrap_"))
        self.addCleanup(shutil.rmtree, tmp, True)
        return tmp


class TestRebootstrap(_ScaffoldHarness):
    """User-managed regions survive a second scaffold."""

    def test_managed_source_files_have_user_region(self) -> None:
        """Each managed source file declares exactly one user-managed region."""
        for rel in MANAGED_SOURCE_FILES:
            content = (self.source_root / rel).read_text()
            self.assertTrue(has_user_region(content), f"{rel} missing a well-formed user-managed region")

    def test_requirements_user_edit_survives(self) -> None:
        target = self._fresh_target()
        self._scaffold_into(target, {"python"})
        req = target / "tools" / "python" / "pyproject.toml"

        # User appends a dependency inside the user-managed region.
        edited = req.read_text().replace(
            "    # --- END user-managed ---",
            '    "flask==3.0.0",\n    # --- END user-managed ---',
            1,
        )
        req.write_text(edited)

        self._scaffold_into(target, {"python"})  # re-bootstrap
        result = req.read_text()
        self.assertIn("flask==3.0.0", result, "user dependency lost on re-bootstrap")
        # pre-commit is an unconditional starter dep (ruff/ty are lint-gated now);
        # its presence proves the baseline was refreshed alongside the user region.
        self.assertIn("pre-commit", result, "starter baseline lost on re-bootstrap")

    def test_publish_settings_survive(self) -> None:
        target = self._fresh_target()
        self._scaffold_into(target, {"python", "go"}, {"publish"})
        config = target / ".publish.toml"
        edited = config.read_text().replace('schema = "{semver}"', 'schema = "{calver}"')
        edited = edited.replace(
            "# --- END user-managed ---",
            '[component_sets.api]\nmodules = ["//modules/a"]\n# --- END user-managed ---',
        )
        config.write_text(edited)

        self._scaffold_into(target, {"python", "go"}, {"publish"})  # re-bootstrap
        settings = tomllib.loads(config.read_text())
        self.assertEqual(settings["repo"]["schema"], "{calver}")
        self.assertEqual(settings["component_sets"], {"api": {"modules": ["//modules/a"]}})
        self.assertIn("semver", settings["schemas"])

    def test_unedited_rebootstrap_is_idempotent(self) -> None:
        target = self._fresh_target()
        self._scaffold_into(target, {"python", "rust"})
        req = target / "tools" / "python" / "pyproject.toml"
        cargo = target / "tools" / "rust" / "Cargo.toml"
        before = (req.read_text(), cargo.read_text())

        self._scaffold_into(target, {"python", "rust"})  # re-bootstrap, no edits
        after = (req.read_text(), cargo.read_text())
        self.assertEqual(before, after, "re-bootstrap with no edits changed managed files")

    def test_cargo_user_edit_stays_under_dependencies(self) -> None:
        target = self._fresh_target()
        self._scaffold_into(target, {"rust"})
        cargo = target / "tools" / "rust" / "Cargo.toml"

        edited = cargo.read_text().replace(
            "# --- END user-managed ---",
            'serde = { version = "1" }\n# --- END user-managed ---',
            1,
        )
        cargo.write_text(edited)

        self._scaffold_into(target, {"rust"})  # re-bootstrap
        result = cargo.read_text()
        self.assertIn("serde", result, "user crate lost on re-bootstrap")
        # The user crate must remain a member of [dependencies].
        self.assertGreater(
            result.index("serde"),
            result.index("[dependencies]"),
            "user crate escaped [dependencies]",
        )

    def test_gitignore_user_edit_survives(self) -> None:
        target = self._fresh_target()
        self._scaffold_into(target, {"python"})
        gi = target / ".gitignore"

        # User appends a project-specific ignore inside the user-managed region.
        edited = gi.read_text().replace(
            "# --- END user-managed ---",
            "secrets/\n# --- END user-managed ---",
            1,
        )
        gi.write_text(edited)

        self._scaffold_into(target, {"python"})  # re-bootstrap
        result = gi.read_text()
        self.assertIn("secrets/", result, "user gitignore entry lost on re-bootstrap")
        # Bazel core ignores prove the baseline was refreshed alongside the user region.
        self.assertIn("/bazel-*", result, "starter baseline lost on re-bootstrap")

    def test_bazelignore_user_edit_survives(self) -> None:
        target = self._fresh_target()
        self._scaffold_into(target, {"python"})
        bi = target / ".bazelignore"

        # User appends a project-specific ignore inside the user-managed region.
        edited = bi.read_text().replace(
            "# --- END user-managed ---",
            "services/postgres/data\n# --- END user-managed ---",
            1,
        )
        bi.write_text(edited)

        self._scaffold_into(target, {"python"})  # re-bootstrap
        result = bi.read_text()
        self.assertIn("services/postgres/data", result, "user bazelignore entry lost on re-bootstrap")
        # The bazel-* symlink ignores prove the baseline was refreshed alongside.
        self.assertIn("bazel-out", result, "starter baseline lost on re-bootstrap")

    def test_downloader_cfg_user_rule_survives(self) -> None:
        target = self._fresh_target()
        self._scaffold_into(target, {"python"})
        cfg = target / "bazel_downloader.cfg"

        # User adds a proxy rewrite inside the user-managed region.
        rule = "rewrite github.com/(.*) proxy.example.com/github/$1"
        cfg.write_text(cfg.read_text().replace("# --- END user-managed ---", f"{rule}\n# --- END user-managed ---", 1))

        self._scaffold_into(target, {"python"})  # re-bootstrap
        result = cfg.read_text()
        self.assertIn(rule, result, "user downloader rule lost on re-bootstrap")
        self.assertIn("Bazel downloader configuration", result, "starter baseline lost on re-bootstrap")

    def test_downloader_cfg_has_the_maven_mirror_only_with_java(self) -> None:
        mirror = "rewrite repo1.maven.org/(.*) maven-central.storage-download.googleapis.com/$1"
        for langs, expected in (({"java"}, True), ({"python"}, False)):
            with self.subTest(langs=langs):
                target = self._fresh_target()
                self._scaffold_into(target, langs)
                self.assertEqual(mirror in (target / "bazel_downloader.cfg").read_text(), expected)

    def test_bazeliskrc_and_project_bazelrc_user_entries_survive(self) -> None:
        target = self._fresh_target()
        self._scaffold_into(target, {"python"})

        # User adds a Bazel mirror and a certificate store inside the regions.
        entries = {
            ".bazeliskrc": "BAZELISK_BASE_URL=https://proxy.example.com/github/bazelbuild/bazel/releases/download",
            "project.bazelrc": "startup --host_jvm_args=-Djavax.net.ssl.trustStore=/etc/ssl/cacerts",
        }
        marker = "# --- END user-managed ---"
        for rel, entry in entries.items():
            path = target / rel
            path.write_text(path.read_text().replace(marker, f"{entry}\n{marker}", 1))

        self._scaffold_into(target, {"python"})  # re-bootstrap
        for rel, entry in entries.items():
            self.assertIn(entry, (target / rel).read_text(), f"user entry in {rel} lost on re-bootstrap")

    def test_module_bazel_user_entry_survives(self) -> None:
        target = self._fresh_target()
        self._scaffold_into(target, {"rust"})
        module = target / "MODULE.bazel"

        # User includes a segment of their own inside the user-managed region.
        entry = 'include("//tools/kotlin:kotlin_segment.MODULE.bazel")'
        marker = "# --- END user-managed ---"
        module.write_text(module.read_text().replace(marker, f"{entry}\n{marker}", 1))

        self._scaffold_into(target, {"rust", "go"})  # re-bootstrap, adding a language
        result = module.read_text()
        self.assertIn(entry, result, "user include lost on re-bootstrap")
        # The added language's segment proves the baseline was refreshed alongside.
        self.assertIn("go_segment.MODULE.bazel", result, "starter baseline lost on re-bootstrap")

    def test_file_predating_its_user_region_is_replaced_with_a_note(self) -> None:
        """A target written before its file gained a region has nothing to
        splice: it is replaced, and the run says so."""
        target = self._fresh_target()
        self._scaffold_into(target, {"python"})
        cfg = target / "bazel_downloader.cfg"
        cfg.write_text("rewrite github.com/(.*) proxy.example.com/github/$1\n")  # no region

        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            self._scaffold_into(target, {"python"})  # re-bootstrap
        self.assertTrue(has_user_region(cfg.read_text()), "replaced file should carry the region")
        self.assertIn("had no user-managed region and was replaced", out.getvalue())

        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            self._scaffold_into(target, {"python"})  # region present now: no note
        self.assertNotIn("had no user-managed region", out.getvalue())

    def test_clang_tidy_user_edit_stays_inside_checks(self) -> None:
        target = self._fresh_target()
        self._scaffold_into(target, {"cpp"})
        tidy = target / ".clang-tidy"

        # User disables a check inside the user-managed region (a list item).
        edited = tidy.read_text().replace(
            "  # --- END user-managed ---",
            "  - '-readability-magic-numbers'\n  # --- END user-managed ---",
            1,
        )
        tidy.write_text(edited)

        self._scaffold_into(target, {"cpp"})  # re-bootstrap
        result = tidy.read_text()
        self.assertIn("- '-readability-magic-numbers'", result, "user check glob lost on re-bootstrap")
        # Starter globs prove the baseline was refreshed alongside the user region.
        self.assertIn("- '-bugprone-easily-swappable-parameters'", result, "starter baseline lost on re-bootstrap")
        # The user glob must stay a member of the Checks list — after the
        # starter globs (last match wins) and before the next top-level key.
        self.assertGreater(
            result.index("- '-readability-magic-numbers'"),
            result.index("- '-bugprone-easily-swappable-parameters'"),
            "user glob precedes the starter globs",
        )
        self.assertLess(
            result.index("- '-readability-magic-numbers'"),
            result.index("WarningsAsErrors:"),
            "user glob escaped the Checks list",
        )

    def test_gomod_is_not_managed(self) -> None:
        """go.mod carries no user-managed region: go rewrites it, so it is merged instead."""
        target = self._fresh_target()
        self._scaffold_into(target, {"go"})
        gomod = (target / "go.mod").read_text()
        self.assertFalse(has_user_region(gomod), "go.mod should not be a managed file")

    def test_go_dependencies_survive_rebootstrap(self) -> None:
        """What `go get` and `bazel mod tidy` added stays; a dropped feature's modules go."""
        target = self._fresh_target()
        self._scaffold_into(target, {"go"}, features={"profiling"})
        gomod = target / "go.mod"
        gosum = target / "go.sum"
        segment = target / "tools" / "go" / "go_segment.MODULE.bazel"
        gomod.write_text(
            gomod.read_text().replace("require (\n", "require (\n\tgithub.com/google/uuid v1.6.0\n", 1)
            + "\nreplace github.com/google/uuid => ../uuid\n"
        )
        gosum.write_text(gosum.read_text() + "github.com/google/uuid v1.6.0 h1:repo=\n")
        segment.write_text(
            segment.read_text().replace(
                '"com_github_stretchr_testify",', '"com_github_stretchr_testify",\n    "com_github_google_uuid",'
            )
        )

        self._scaffold_into(target, {"go"})  # re-bootstrap, profiling deselected
        mod, sums, repos = gomod.read_text(), gosum.read_text(), segment.read_text()
        self.assertIn("github.com/google/uuid v1.6.0", mod)
        self.assertIn("replace github.com/google/uuid => ../uuid", mod)
        self.assertIn("github.com/google/uuid v1.6.0 h1:repo=", sums)
        self.assertIn('"com_github_google_uuid"', repos)
        self.assertIn("github.com/stretchr/testify", mod, "starter baseline lost on re-bootstrap")
        self.assertNotIn("github.com/google/pprof", mod, "deselected profiling left its module behind")
        self.assertNotIn("com_github_google_pprof", repos, "deselected profiling left its repo behind")

        self._scaffold_into(target, {"go"})  # again: nothing more to merge
        self.assertEqual((gomod.read_text(), gosum.read_text(), segment.read_text()), (mod, sums, repos))

    def test_seeded_lock_survives_rebootstrap(self) -> None:
        """A repo's resolved lock is kept: the starter's copy locks other deps."""
        target = self._fresh_target()
        langs = {"python", "rust", "java", "js"}
        self._scaffold_into(target, langs)
        for rel in self.manifest.seed_files:
            self.assertTrue((target / rel).is_file(), f"fresh scaffold did not seed {rel}")
            (target / rel).write_text(f"the repo's own lock: {rel}\n")

        result = self._scaffold_into(target, langs)  # re-bootstrap
        for rel in self.manifest.seed_files:
            self.assertEqual(
                (target / rel).read_text(), f"the repo's own lock: {rel}\n", f"re-bootstrap replaced {rel}"
            )
            # Still the tool's file: recorded, so never reported as an orphan.
            self.assertIn(rel, result.files)
            self.assertNotIn(rel, result.orphans)


class TestRebootstrapJs(_ScaffoldHarness):
    """The js files across a re-bootstrap: the user-managed regions survive, and
    the root package.json stays the starter's."""

    MARKER = "# --- END user-managed ---"

    def _add_to_region(self, path: Path, entry: str) -> None:
        path.write_text(path.read_text().replace(self.MARKER, f"{entry}\n{self.MARKER}", 1))

    def test_pnpm_workspace_user_settings_survive(self) -> None:
        target = self._fresh_target()
        self._scaffold_into(target, {"js"})
        workspace = target / "pnpm-workspace.yaml"

        # User adds a package directory and allows one install script. The
        # region starts in the package list and ends after allowBuilds.
        begin = "  # --- BEGIN user-managed ---\n"
        edited = workspace.read_text().replace(begin, f"{begin}  - apps/*\n", 1)
        edited = edited.replace("allowBuilds: {}\n", "allowBuilds:\n  esbuild: true\n", 1)
        self.assertEqual(edited.count("  - apps/*\n") + edited.count("  esbuild: true\n"), 2)
        # The starter stops listing one of its own directories and gains another.
        edited = edited.replace("  - tools/js/tests\n", "  - tools/old_package\n", 1)
        workspace.write_text(edited)

        self._scaffold_into(target, {"js"})  # re-bootstrap
        result = workspace.read_text()
        self.assertIn("  - apps/*\n", result, "user package directory lost on re-bootstrap")
        self.assertIn("  esbuild: true\n", result, "user allowBuilds entry lost on re-bootstrap")
        self.assertNotIn("allowBuilds: {}", result, "starter default came back beside the user's value")
        # The starter's own entries are outside the region, so they are refreshed.
        self.assertIn("  - tools/js/tests\n", result, "the starter's package directory was not refreshed")
        self.assertNotIn("tools/old_package", result, "a package directory the starter dropped is still listed")
        self.assertIn("minimumReleaseAge:", result, "starter baseline lost on re-bootstrap")
        # The user's directory stays in the list: after the starter's, before allowBuilds.
        self.assertLess(result.index("  - modules/*\n"), result.index("  - apps/*\n"))
        self.assertLess(result.index("  - apps/*\n"), result.index("allowBuilds:"))

    def test_pnpm_package_list_follows_a_renamed_code_dir_on_each_run(self) -> None:
        target = self._fresh_target()
        self._scaffold_into(target, {"js"}, module_dir="services")
        workspace = target / "pnpm-workspace.yaml"
        before = workspace.read_text()
        self.assertIn("  - services/*\n", before)
        self.assertNotIn("modules/", before)

        self._scaffold_into(target, {"js"}, module_dir="services")  # re-bootstrap
        self.assertEqual(workspace.read_text(), before)

    def test_repo_bazel_user_call_survives_and_stays_first(self) -> None:
        target = self._fresh_target()
        self._scaffold_into(target, {"js"})
        repo_bazel = target / "REPO.bazel"
        call = 'repo(default_package_metadata = ["//:license"])'
        self._add_to_region(repo_bazel, call)

        self._scaffold_into(target, {"js"})  # re-bootstrap
        result = repo_bazel.read_text()
        self.assertIn(call, result, "user repo() call lost on re-bootstrap")
        self.assertIn('ignore_directories(["**/node_modules"])', result, "starter baseline lost on re-bootstrap")
        # Bazel accepts repo() only as the first statement of the file.
        self.assertLess(result.index(call), result.index("ignore_directories("), "repo() is no longer first")

    def test_prettierignore_user_entry_survives_a_changed_selection(self) -> None:
        target = self._fresh_target()
        self._scaffold_into(target, {"js"})
        ignore = target / ".prettierignore"
        self._add_to_region(ignore, "modules/app/generated/")
        self.assertNotIn("maven_install.json", ignore.read_text())

        self._scaffold_into(target, {"js", "java"})  # re-bootstrap, adding Java
        result = ignore.read_text()
        self.assertIn("modules/app/generated/", result, "user ignore entry lost on re-bootstrap")
        self.assertIn("tools/java/maven_install.json", result, "the added language's entry is missing")

    def test_root_package_json_keeps_the_packages_of_the_repo(self) -> None:
        """package.json is JSON, so it can hold no user-managed region. A
        re-bootstrap merges it: the packages and keys of the repo stay."""
        target = self._fresh_target()
        self._scaffold_into(target, {"js"})
        root = target / "package.json"
        starter = json.loads(root.read_text())
        self.assertEqual(set(starter["devDependencies"]), {"prettier", "typescript"})
        self.assertNotIn("dependencies", starter, "a scaffold must not get the packages of the example modules")

        repo = dict(starter, name="app", dependencies={"react": "19.3.1"})
        repo["devDependencies"] = dict(starter["devDependencies"], **{"@types/react": "19.3.0", "prettier": "99.0.0"})
        root.write_text(json.dumps(repo, indent=2) + "\n")

        result = self._scaffold_into(target, {"js"})  # re-bootstrap
        merged = json.loads(root.read_text())
        self.assertEqual(merged["name"], "app")
        self.assertEqual(merged["dependencies"], {"react": "19.3.1"})
        self.assertEqual(merged["devDependencies"]["@types/react"], "19.3.0")
        # The repo is ahead of the starter for this tool: its version stays.
        self.assertEqual(merged["devDependencies"]["prettier"], "99.0.0")
        self.assertEqual(merged["devDependencies"]["typescript"], starter["devDependencies"]["typescript"])
        self.assertIn("package.json", result.files)
        self.assertEqual(result.orphans, {})

    def test_a_removed_starter_package_comes_back(self) -> None:
        target = self._fresh_target()
        self._scaffold_into(target, {"js"})
        root = target / "package.json"
        root.write_text('{ "private": true, "dependencies": { "left-pad": "1.3.0" } }\n')

        self._scaffold_into(target, {"js"})  # re-bootstrap
        merged = json.loads(root.read_text())
        self.assertEqual(set(merged["devDependencies"]), {"prettier", "typescript"})
        self.assertEqual(merged["dependencies"], {"left-pad": "1.3.0"})

    def test_electron_package_gets_the_version_of_the_starter(self) -> None:
        """The `electron` package has the version of the Electron archives,
        which a re-bootstrap replaces. So the starter's version wins, also
        over a higher one of the repo."""
        starter = json.loads((self.source_root / "package.json").read_text())["devDependencies"]["electron"]
        target = self._fresh_target()
        self._scaffold_into(target, {"js"}, features={"electron"})
        root = target / "package.json"
        repo = json.loads(root.read_text())
        self.assertEqual(set(repo["devDependencies"]), {"electron", "prettier", "resedit", "typescript"})
        self.assertEqual(repo["devDependencies"]["electron"], starter)

        for repo_version in ("1.0.0", "999.0.0"):
            repo["devDependencies"]["electron"] = repo_version
            root.write_text(json.dumps(repo, indent=2) + "\n")
            self._scaffold_into(target, {"js"}, features={"electron"})  # re-bootstrap
            self.assertEqual(json.loads(root.read_text())["devDependencies"]["electron"], starter)

    def test_without_the_electron_feature_the_package_is_the_repos_own(self) -> None:
        target = self._fresh_target()
        self._scaffold_into(target, {"js"})
        root = target / "package.json"
        repo = json.loads(root.read_text())
        self.assertNotIn("electron", repo["devDependencies"])
        repo["devDependencies"]["electron"] = "1.0.0"
        root.write_text(json.dumps(repo, indent=2) + "\n")

        self._scaffold_into(target, {"js"})  # re-bootstrap
        self.assertEqual(json.loads(root.read_text())["devDependencies"]["electron"], "1.0.0")

    def test_adding_js_to_a_repo_with_its_own_root_package_json_merges_it(self) -> None:
        target = self._fresh_target()
        self._scaffold_into(target, {"python"})
        root = target / "package.json"
        root.write_text('{ "name": "site", "devDependencies": { "left-pad": "1.3.0" } }\n')

        self._scaffold_into(target, {"python", "js"})  # re-bootstrap, adding js
        merged = json.loads(root.read_text())
        self.assertEqual(merged["name"], "site")
        self.assertEqual(set(merged["devDependencies"]), {"left-pad", "prettier", "typescript"})

    def test_lint_package_json_keeps_a_plugin_of_the_repo(self) -> None:
        target = self._fresh_target()
        self._scaffold_into(target, {"js", "go"}, features={"lint"})
        package = target / "tools" / "lint" / "package.json"
        starter = json.loads(package.read_text())
        repo = json.loads(package.read_text())
        repo["devDependencies"]["eslint-plugin-import"] = "2.31.0"
        package.write_text(json.dumps(repo, indent=2) + "\n")

        self._scaffold_into(target, {"js", "go"}, features={"lint"})  # re-bootstrap
        merged = json.loads(package.read_text())
        self.assertEqual(merged["devDependencies"]["eslint-plugin-import"], "2.31.0")
        for name, spec in starter["devDependencies"].items():
            self.assertEqual(merged["devDependencies"][name], spec)

    def test_unedited_js_rebootstrap_is_idempotent(self) -> None:
        target = self._fresh_target()
        self._scaffold_into(target, {"js", "go"}, features={"electron", "lint"})
        managed = ["package.json", "pnpm-lock.yaml", "pnpm-workspace.yaml", "REPO.bazel", ".prettierignore"]
        managed += ["MODULE.bazel", "BUILD", ".gitignore", "tools/format/BUILD", "tools/js/BUILD"]
        managed += ["tools/electron/defs.bzl", "README.md"]
        managed += ["tools/lint/package.json", "tools/lint/eslint.config.mjs", "tools/lint/BUILD"]
        before = {rel: (target / rel).read_text() for rel in managed}

        result = self._scaffold_into(target, {"js", "go"}, features={"electron", "lint"})  # no edits
        self.assertEqual({rel: (target / rel).read_text() for rel in managed}, before)
        self.assertEqual(result.orphans, {})

    def test_eslint_config_user_objects_survive(self) -> None:
        target = self._fresh_target()
        self._scaffold_into(target, {"js", "go"}, features={"lint"})
        config = target / "tools" / "lint" / "eslint.config.mjs"
        entry = '  { rules: { "no-console": "error" } },'
        marker = "  // --- END user-managed ---"
        config.write_text(config.read_text().replace(marker, f"{entry}\n{marker}", 1))
        self.assertIn(entry, config.read_text())

        self._scaffold_into(target, {"js", "go"}, features={"lint"})  # re-bootstrap
        result = config.read_text()
        self.assertIn(entry, result, "user ESLint object lost on re-bootstrap")
        self.assertIn("tseslint.configs.recommendedTypeChecked", result, "starter baseline lost on re-bootstrap")
        # The user's object is an argument of defineConfig, after the starter's.
        self.assertLess(result.index("recommendedTypeChecked"), result.index(entry))
        self.assertLess(result.index(entry), result.rindex(");"))

    def test_lint_feature_adds_and_removes_the_eslint_wiring(self) -> None:
        target = self._fresh_target()
        self._scaffold_into(target, {"js"})
        workspace = target / "pnpm-workspace.yaml"
        self._add_to_region(workspace, "  - apps/*")
        self.assertNotIn("tools/lint", workspace.read_text())

        self._scaffold_into(target, {"js", "go"}, features={"lint"})  # add lint
        text = workspace.read_text()
        self.assertIn("  - tools/lint\n", text)
        self.assertIn("packageExtensions:", text)
        self.assertIn("  - apps/*\n", text, "user package directory lost when lint was added")
        self.assertTrue((target / "tools" / "lint" / "package.json").is_file())

        prune = compute_prune_set(self.manifest, {"js", "go"}, {"lint"}, {"js", "go"}, set())
        self.assertLessEqual(
            {"tools/lint/package.json", "tools/lint/eslint.config.mjs", "tools/lint/gazelle/js.go"}, prune
        )
        prune_paths(target, [r for r in prune if (target / r).exists()])
        self._scaffold_into(target, {"js", "go"})  # drop lint
        text = workspace.read_text()
        self.assertNotIn("tools/lint", text)
        self.assertNotIn("packageExtensions", text)
        self.assertIn("  - apps/*\n", text)
        for rel in ("package.json", "eslint.config.mjs", "linters.bzl", "BUILD", "gazelle/js.go"):
            self.assertFalse((target / "tools" / "lint" / rel).exists(), f"tools/lint/{rel} should be pruned")


class TestReviewComparesLikeWithLike(_ScaffoldHarness):
    """``--review`` compares the rendered file after the repo rename, as the
    file on disk already is."""

    def _recording_confirm(self) -> tuple[list[tuple[str, str, str]], ConfirmOverwrite]:
        calls: list[tuple[str, str, str]] = []

        def confirm(dst: Path, existing: str, new_content: str) -> bool:
            calls.append((dst.name, existing, new_content))
            return True

        return calls, confirm

    def test_an_unedited_repo_is_not_asked_about(self) -> None:
        """The rename alone is no difference: nothing to review."""
        target = self._fresh_target()
        self._scaffold_into(target, {"python"})
        self.assertIn(TEST_REPO_NAME, (target / "MODULE.bazel").read_text())

        calls, confirm = self._recording_confirm()
        self._scaffold_into(target, {"python"}, confirm=confirm)
        self.assertEqual([name for name, _, _ in calls], [])

    def test_a_real_edit_is_shown_without_the_rename(self) -> None:
        target = self._fresh_target()
        self._scaffold_into(target, {"python"})
        module = target / "MODULE.bazel"
        module.write_text(module.read_text() + "# a local edit outside any user-managed region\n")

        calls, confirm = self._recording_confirm()
        self._scaffold_into(target, {"python"}, confirm=confirm)
        self.assertEqual([name for name, _, _ in calls], ["MODULE.bazel"])
        _, existing, new_content = calls[0]
        self.assertNotIn(self.manifest.original_name, new_content, "the starter's name must not be offered")
        changed = set(existing.splitlines()) ^ set(new_content.splitlines())
        self.assertEqual(changed, {"# a local edit outside any user-managed region"})


class TestReviewCoversFilesListedByName(_ScaffoldHarness):
    """``--review`` also asks about a plain copy that the manifest lists by
    name, such as a root config file. A file of a tool directory is not asked
    about."""

    def _answering(self, answer: bool) -> tuple[list[str], ConfirmOverwrite]:
        asked: list[str] = []

        def confirm(dst: Path, existing: str, new_content: str) -> bool:
            asked.append(dst.name)
            return answer

        return asked, confirm

    def test_a_changed_config_file_is_asked_about_and_can_be_kept(self) -> None:
        target = self._fresh_target()
        self._scaffold_into(target, {"python"})
        config = target / "ty.toml"
        starter = config.read_text()
        config.write_text(starter + "# a local setting\n")

        asked, confirm = self._answering(False)
        result = self._scaffold_into(target, {"python"}, confirm=confirm)
        self.assertEqual(asked, ["ty.toml"])
        self.assertEqual(config.read_text(), starter + "# a local setting\n", "a declined file must stay")
        # Kept, and still a file of the tool: in the inventory, never an orphan.
        self.assertIn("ty.toml", result.files)
        self.assertEqual(result.orphans, {})

        asked, confirm = self._answering(True)
        self._scaffold_into(target, {"python"}, confirm=confirm)
        self.assertEqual(asked, ["ty.toml"])
        self.assertEqual(config.read_text(), starter)

    def test_a_merge_that_changes_package_json_is_asked_about(self) -> None:
        target = self._fresh_target()
        self._scaffold_into(target, {"js"})
        root = target / "package.json"
        starter = json.loads(root.read_text())

        # A package of the repo needs no change in the file: no question.
        repo = dict(starter, dependencies={"left-pad": "1.3.0"})
        root.write_text(json.dumps(repo, indent=2) + "\n")
        asked, confirm = self._answering(False)
        self._scaffold_into(target, {"js"}, confirm=confirm)
        self.assertEqual(asked, [])

        # A starter tool at a lower version: the merge raises it, so it asks.
        repo["devDependencies"] = dict(starter["devDependencies"], typescript="1.0.0")
        lowered = json.dumps(repo, indent=2) + "\n"
        root.write_text(lowered)
        asked, confirm = self._answering(False)
        self._scaffold_into(target, {"js"}, confirm=confirm)
        self.assertEqual(asked, ["package.json"])
        self.assertEqual(root.read_text(), lowered, "a declined merge must leave the file")

        asked, confirm = self._answering(True)
        self._scaffold_into(target, {"js"}, confirm=confirm)
        merged = json.loads(root.read_text())
        self.assertEqual(merged["devDependencies"]["typescript"], starter["devDependencies"]["typescript"])
        self.assertEqual(merged["dependencies"], {"left-pad": "1.3.0"})

    def test_a_file_of_a_tool_directory_is_replaced_without_a_question(self) -> None:
        target = self._fresh_target()
        self._scaffold_into(target, {"js"})
        tool_file = target / "tools" / "js" / "defs.bzl"
        starter = tool_file.read_text()
        tool_file.write_text(starter + "# a local edit\n")

        asked, confirm = self._answering(False)
        self._scaffold_into(target, {"js"}, confirm=confirm)
        self.assertEqual(asked, [])
        self.assertEqual(tool_file.read_text(), starter)


class TestRenameTouchesOnlyWhatTheToolWrote(_ScaffoldHarness):
    """The repo rename applies to the starter's text, never to the user's."""

    STARTER = "omniglot-bazel-starter"
    MENTION = "Bootstrapped from omniglot-bazel-starter; see its README.\n"

    def _write(self, target: Path, rel: str) -> Path:
        path = target / rel
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(self.MENTION)
        return path

    def test_user_files_keep_their_mention_of_the_starter(self) -> None:
        """Documents and code the tool never wrote: untouched by a re-bootstrap."""
        target = self._fresh_target()
        self._scaffold_into(target, {"python"})
        theirs = [
            self._write(target, rel)
            for rel in ("docs/bootstrap.md", "NOTES.md", "modules/app/README.md", "modules/app/main.py")
        ]
        self._scaffold_into(target, {"python"})
        for path in theirs:
            self.assertEqual(path.read_text(), self.MENTION, path.relative_to(target))

    def test_existing_files_survive_a_first_bootstrap_into_their_directory(self) -> None:
        target = self._fresh_target()
        theirs = [self._write(target, rel) for rel in ("docs/design.md", "src/legacy/tool.py")]
        self._scaffold_into(target, {"python"})
        for path in theirs:
            self.assertEqual(path.read_text(), self.MENTION, path.relative_to(target))

    def test_a_user_managed_region_is_left_as_the_user_wrote_it(self) -> None:
        target = self._fresh_target()
        self._scaffold_into(target, {"python"})
        ignore = target / ".gitignore"
        ignore.write_text(
            ignore.read_text().replace(
                "# --- END user-managed ---", "# kept from omniglot-bazel-starter\n# --- END user-managed ---", 1
            )
        )
        self._scaffold_into(target, {"python"})
        self.assertIn("# kept from omniglot-bazel-starter", ignore.read_text())

    def test_orphans_are_not_rewritten(self) -> None:
        target = self._fresh_target()
        self._scaffold_into(target, {"python"})
        orphan = self._write(target, "tools/python/dropped.md")
        inventory = read_bootstrap_inventory(target) or {}
        write_bootstrap_marker(target, "modules", {"python"}, set(), files=[*inventory, "tools/python/dropped.md"])
        result = self._scaffold_into(target, {"python"})
        self.assertIn("tools/python/dropped.md", result.orphans)
        self.assertEqual(orphan.read_text(), self.MENTION)

    def test_the_starters_own_files_are_still_renamed(self) -> None:
        """Verbatim copies and rendered files alike."""
        target = self._fresh_target()
        self._scaffold_into(target, {"python", "go"}, features={"publish"})
        for rel in ("tools/publish/gazelle/lang.go", "tools/publish/lang/python_publish_defs.bzl", "MODULE.bazel"):
            content = (target / rel).read_text()
            self.assertNotIn(self.STARTER, content, rel)
            self.assertIn(TEST_REPO_NAME, content, rel)


class TestDetect(_ScaffoldHarness):
    """detect_repo reads a scaffolded repo's name, languages, and features."""

    def test_detects_name_languages_no_features(self) -> None:
        target = self._fresh_target()
        self._scaffold_into(target, {"python", "rust"})
        detected = detect_repo(target, self.manifest)
        if detected is None:
            self.fail("expected detect_repo to recognize the scaffolded repo")
        self.assertEqual(detected.name, TEST_REPO_NAME)
        self.assertEqual(detected.languages, {"python", "rust"})
        self.assertEqual(detected.features, set())

    def test_detects_feature_and_promoted_language(self) -> None:
        # publish requires go, so scaffolding it promotes go into the repo.
        target = self._fresh_target()
        self._scaffold_into(target, {"python", "go"}, features={"publish"})
        detected = detect_repo(target, self.manifest)
        if detected is None:
            self.fail("expected detect_repo to recognize the scaffolded repo")
        self.assertIn("go", detected.languages)
        self.assertEqual(detected.features, {"publish"})

    def test_detects_electron_and_its_promoted_js(self) -> None:
        # electron requires js, so scaffolding it puts js into the repo.
        target = self._fresh_target()
        self._scaffold_into(target, {"python", "js"}, features={"electron"})
        detected = detect_repo(target, self.manifest)
        if detected is None:
            self.fail("expected detect_repo to recognize the scaffolded repo")
        self.assertEqual(detected.languages, {"python", "js"})
        self.assertEqual(detected.features, {"electron"})

    def test_detects_custom_module_dir(self) -> None:
        target = self._fresh_target()
        self._scaffold_into(target, {"python"}, module_dir="services")
        detected = detect_repo(target, self.manifest)
        if detected is None:
            self.fail("expected detect_repo to recognize the scaffolded repo")
        self.assertEqual(detected.module_dir, "services")

    def test_returns_none_for_non_repo(self) -> None:
        self.assertIsNone(detect_repo(self._fresh_target(), self.manifest))

    def test_returns_none_without_marker(self) -> None:
        # Detection is marker-driven: a repo with MODULE.bazel but no marker
        # (e.g. scaffolded before the marker existed) is treated as un-detected,
        # so the CLI asks the user rather than guessing from the filesystem.
        target = self._fresh_target()
        self._scaffold_into(target, {"python", "rust"})
        (target / BOOTSTRAP_MARKER_FILE).unlink()
        self.assertIsNone(detect_repo(target, self.manifest))

    def test_marker_is_authoritative_over_filesystem(self) -> None:
        # The marker — not the on-disk tool dirs — is the source of truth.
        target = self._fresh_target()
        self._scaffold_into(target, {"python"})  # filesystem has only python
        write_bootstrap_marker(target, "custom", {"python", "go"}, {"lint"})
        detected = detect_repo(target, self.manifest)
        if detected is None:
            self.fail("expected detect_repo to recognize the scaffolded repo")
        self.assertEqual(detected.languages, {"python", "go"})
        self.assertEqual(detected.features, {"lint"})
        self.assertEqual(detected.module_dir, "custom")


class TestComputePruneSet(_ScaffoldHarness):
    """compute_prune_set — pure diff of old vs new shipped paths (no filesystem)."""

    def test_no_change_is_empty(self) -> None:
        prune = compute_prune_set(self.manifest, {"python", "rust"}, set(), {"python", "rust"}, set())
        self.assertEqual(prune, set())

    def test_remove_all_features_lists_owned_and_gated(self) -> None:
        prune = compute_prune_set(
            self.manifest,
            old_languages={"python", "go"},
            old_features={"publish", "lint"},
            new_languages={"python", "go"},
            new_features=set(),
        )
        expected = {
            # publish-owned (directory + composite files)
            "tools/publish",
            ".publish.toml",
            "tools/publish/BUILD",
            "tools/publish/tests/BUILD",
            "tools/publish/gazelle/lang.go",
            # lint-owned: the gazelle extension is enumerated file-by-file (no
            # verbatim directory), so each composite file is owned individually.
            "tools/lint/linters.bzl",
            "tools/lint/BUILD",
            "tools/lint/gazelle/lang.go",
            "tools/lint/gazelle/BUILD",
            "tools/lint/gazelle/kinds.go",
            "tools/lint/gazelle/generate.go",
            # Single-language generator: only python.go, since the old selection
            # had python (not cpp/rust/java) among its languages.
            "tools/lint/gazelle/python.go",
            # Shared gazelle vocabulary — owned by lint OR publish, so dropping
            # BOTH (as here) prunes it; dropping only one would keep it.
            "tools/gazelle/directives/directives.go",
            "tools/gazelle/directives/BUILD",
            "tools/gazelle/vocab/vocab.go",
            "tools/gazelle/vocab/BUILD",
            # when_feature_absent.lint configs (gated term) — independent of language
            ".nogo_config.json",
            ".pmd.xml",
            ".spotbugs-exclude.xml",
        }
        self.assertEqual(prune, expected)

    def test_remove_language_prunes_only_its_artifacts(self) -> None:
        prune = compute_prune_set(self.manifest, {"python", "rust"}, set(), {"python"}, set())
        # Rust-owned dir, composite, and root config files are pruned.
        self.assertIn("tools/rust", prune)
        self.assertIn("tools/rust/Cargo.toml", prune)
        self.assertIn(".rustfmt.toml", prune)
        self.assertIn(".clippy.toml", prune)
        # Nothing Python-owned is touched.
        self.assertFalse(any(p.startswith("tools/python") for p in prune), prune)

    def test_remove_js_prunes_exactly_its_artifacts(self) -> None:
        prune = compute_prune_set(self.manifest, {"python", "js"}, set(), {"python"}, set())
        self.assertEqual(
            prune,
            {"tools/js", "package.json", "pnpm-lock.yaml", "pnpm-workspace.yaml", "REPO.bazel", ".prettierignore"},
        )

    def test_remove_electron_prunes_only_its_directory(self) -> None:
        prune = compute_prune_set(self.manifest, {"js"}, {"electron"}, {"js"}, set())
        self.assertEqual(prune, {"tools/electron"})

    def test_remove_publish_images_prunes_only_its_files(self) -> None:
        prune = compute_prune_set(
            self.manifest, {"python", "go"}, {"publish", "publish_images"}, {"python", "go"}, {"publish"}
        )
        self.assertEqual(prune, set(self.manifest.excluded_when_feature_absent["publish_images"]))

    def test_remove_vendor_toolchains_prunes_only_its_files(self) -> None:
        prune = compute_prune_set(
            self.manifest,
            {"java", "cpp"},
            {"host_toolchains", "vendor_toolchains"},
            {"java", "cpp"},
            {"host_toolchains"},
        )
        self.assertEqual(
            prune,
            {
                "tools/java/toolchains/local_corretto_toolchains.bzl",
                "tools/java/toolchains/local_corretto_toolchains_setup.ps1",
                "tools/java/toolchains/local_corretto_toolchains_setup.sh",
                "tools/java/toolchains/remote_corretto_toolchains.bzl",
            },
        )

    def test_host_toolchains_are_not_pruned_while_vendor_requires_them(self) -> None:
        prune = compute_prune_set(
            self.manifest, {"java"}, {"host_toolchains", "vendor_toolchains"}, {"java"}, {"vendor_toolchains"}
        )
        self.assertEqual(prune, set())

    def test_js_is_not_pruned_while_electron_requires_it(self) -> None:
        """Unchecking js with electron still selected removes nothing: the
        feature keeps the language in, as lint does for go."""
        prune = compute_prune_set(self.manifest, {"python", "js"}, {"electron"}, {"python"}, {"electron"})
        self.assertEqual(prune, set())


class TestPrunePaths(_ScaffoldHarness):
    """prune_paths — filesystem deletion, tolerant of overlap and missing paths."""

    def test_deletes_files_and_dirs_tolerating_overlap(self) -> None:
        target = self._fresh_target()
        (target / "tools" / "rust").mkdir(parents=True)
        (target / "tools" / "rust" / "Cargo.toml").write_text("x")
        (target / ".rustfmt.toml").write_text("y")
        # Parent + child overlap, plus a non-existent path — all handled.
        removed = prune_paths(target, ["tools/rust/Cargo.toml", "tools/rust", ".rustfmt.toml", "does/not/exist"])
        self.assertFalse((target / "tools" / "rust").exists())
        self.assertFalse((target / ".rustfmt.toml").exists())
        # Child removed as a no-op once its parent dir was deleted (sorted order).
        self.assertNotIn("tools/rust/Cargo.toml", removed)
        self.assertIn("tools/rust", removed)
        self.assertIn(".rustfmt.toml", removed)
        self.assertNotIn("does/not/exist", removed)


class TestFeatureOverride(_ScaffoldHarness):
    """End-to-end: re-bootstrap with a changed selection (the CLI's add/prune flow)."""

    def test_add_feature_promotes_language_and_ships_artifacts(self) -> None:
        target = self._fresh_target()
        self._scaffold_into(target, {"python"})
        self.assertFalse((target / "go.mod").exists())
        self.assertFalse((target / "tools" / "lint" / "linters.bzl").exists())

        # Adding lint promotes go (CLI does this via _promote_for_features).
        self._scaffold_into(target, {"python", "go"}, features={"lint"})
        self.assertTrue((target / "go.mod").exists())
        self.assertTrue((target / "tools" / "lint" / "linters.bzl").exists())
        # Lint deps are now present in pyproject.toml (re-rendered with lint on).
        self.assertIn("ty", (target / "tools" / "python" / "pyproject.toml").read_text())

    def test_remove_features_prunes_orphans_and_self_heals_composites(self) -> None:
        target = self._fresh_target()
        self._scaffold_into(target, {"python", "go"}, features={"publish", "lint"})
        # Owner-specific artifacts are present after the first scaffold.
        for rel in ("tools/publish", ".publish.toml", "tools/lint/linters.bzl"):
            self.assertTrue((target / rel).exists(), f"{rel} should exist before pruning")

        # Simulate the CLI: compute the prune set, delete existing paths, re-scaffold.
        prune = compute_prune_set(self.manifest, {"python", "go"}, {"publish", "lint"}, {"python", "go"}, set())
        prune_paths(target, [r for r in prune if (target / r).exists()])
        self._scaffold_into(target, {"python", "go"}, features=set())

        # Owner-specific artifacts are gone.
        for rel in ("tools/publish", ".publish.toml", "tools/lint/linters.bzl"):
            self.assertFalse((target / rel).exists(), f"{rel} should be pruned")
        # Language tooling survives (python is still selected).
        self.assertTrue((target / "tools" / "python").is_dir())
        self.assertTrue((target / "tools" / "python" / "pyproject.toml").exists())
        # Composite files self-heal: lint deps stripped, unconditional dep kept.
        req = (target / "tools" / "python" / "pyproject.toml").read_text()
        self.assertIn("pre-commit", req)
        self.assertNotIn("ty", req)

    def test_add_electron_promotes_js_then_remove_both(self) -> None:
        target = self._fresh_target()
        self._scaffold_into(target, {"python"})
        self.assertFalse((target / "package.json").exists())

        # Adding electron promotes js (the CLI does this via _promote_for_features).
        self._scaffold_into(target, {"python", "js"}, features={"electron"})
        for rel in ("package.json", "pnpm-lock.yaml", "pnpm-workspace.yaml", "REPO.bazel", "tools/js/defs.bzl"):
            self.assertTrue((target / rel).is_file(), f"{rel} should ship once electron brings js in")
        self.assertTrue((target / "tools" / "electron" / "defs.bzl").is_file())
        module_bazel = (target / "MODULE.bazel").read_text()
        self.assertIn("js_segment.MODULE.bazel", module_bazel)
        self.assertIn("electron_segment.MODULE.bazel", module_bazel)
        self.assertIn('javascript = ":prettier"', (target / "tools" / "format" / "BUILD").read_text())

        # Simulate the CLI: compute the prune set, delete existing paths, re-scaffold.
        prune = compute_prune_set(self.manifest, {"python", "js"}, {"electron"}, {"python"}, set())
        prune_paths(target, [r for r in prune if (target / r).exists()])
        result = self._scaffold_into(target, {"python"})

        for rel in ("package.json", "pnpm-lock.yaml", "pnpm-workspace.yaml", "REPO.bazel", ".prettierignore"):
            self.assertFalse((target / rel).exists(), f"{rel} should be pruned")
        self.assertFalse((target / "tools" / "js").exists())
        self.assertFalse((target / "tools" / "electron").exists())
        self.assertEqual(result.orphans, {})
        # Composite files self-heal: no js or electron wiring is left.
        module_bazel = (target / "MODULE.bazel").read_text()
        self.assertNotIn("js_segment", module_bazel)
        self.assertNotIn("electron", module_bazel)
        self.assertNotIn("npm", (target / "BUILD").read_text())
        self.assertNotIn("prettier", (target / "tools" / "format" / "BUILD").read_text())
        self.assertNotIn("node_modules", (target / ".gitignore").read_text())
        self.assertNotIn("pnpm", (target / "README.md").read_text())
        # Python tooling survives.
        self.assertTrue((target / "tools" / "python" / "pyproject.toml").is_file())


class TestBootstrapMarker(_ScaffoldHarness):
    """The .omniglot_bootstrap.toml marker round-trips the selection exactly."""

    def test_scaffold_writes_marker(self) -> None:
        target = self._fresh_target()
        self._scaffold_into(target, {"python", "go"}, features={"publish"}, module_dir="services")
        marker = read_bootstrap_marker(target, self.manifest)
        if marker is None:
            self.fail("scaffold did not write a readable marker")
        languages, features, module_dir = marker
        self.assertEqual(module_dir, "services")
        self.assertEqual(languages, {"python", "go"})
        self.assertEqual(features, {"publish"})

    def test_marker_records_when_the_scaffold_was_written(self) -> None:
        # Nothing reads it back; it exists so a stale generated file can be
        # dated against the starter's history.
        target = self._fresh_target()
        before = datetime.now(UTC).replace(microsecond=0)
        self._scaffold_into(target, {"python"})
        stamp = tomllib.loads((target / BOOTSTRAP_MARKER_FILE).read_text())["repo"]["bootstrapped_at"]
        written = datetime.strptime(stamp, "%Y-%m-%dT%H:%M:%SZ").replace(tzinfo=UTC)
        self.assertGreaterEqual(written, before)
        self.assertLessEqual(written, datetime.now(UTC))

    def test_rebootstrap_refreshes_the_timestamp(self) -> None:
        target = self._fresh_target()
        self._scaffold_into(target, {"python"})
        marker = target / BOOTSTRAP_MARKER_FILE
        marker.write_text(
            marker.read_text().replace(
                tomllib.loads(marker.read_text())["repo"]["bootstrapped_at"], "2000-01-01T00:00:00Z"
            )
        )
        self._scaffold_into(target, {"python"})
        refreshed = tomllib.loads(marker.read_text())["repo"]["bootstrapped_at"]
        self.assertNotEqual(refreshed, "2000-01-01T00:00:00Z")

    def test_marker_records_the_starter_revision(self) -> None:
        # The source root is this repo, so the scaffold should be pinned to a
        # real commit — that is what dates a generated file exactly.
        target = self._fresh_target()
        self._scaffold_into(target, {"python"})
        repo = tomllib.loads((target / BOOTSTRAP_MARKER_FILE).read_text())["repo"]
        revision = repo["starter_revision"]
        sha = revision.removesuffix("-dirty")
        self.assertRegex(sha, r"^[0-9a-f]{40}$")
        head = subprocess.run(  # noqa: S603
            ["git", "-C", str(self.source_root), "rev-parse", "HEAD"],  # noqa: S607
            capture_output=True,
            text=True,
            check=True,
        ).stdout.strip()
        self.assertEqual(sha, head)

    def test_starter_revision_omitted_outside_a_git_checkout(self) -> None:
        # Scaffolding from an unpacked tarball is legitimate; the field is
        # dropped rather than recorded as a guess.
        target = self._fresh_target()
        self.assertIsNone(starter_revision(target))  # fresh temp dir, no git
        write_bootstrap_marker(target, "modules", {"python"}, set(), source_root=target)
        repo = tomllib.loads((target / BOOTSTRAP_MARKER_FILE).read_text())["repo"]
        self.assertNotIn("starter_revision", repo)
        self.assertIn("bootstrapped_at", repo)

    def test_read_marker_drops_unknown_keys(self) -> None:
        target = self._fresh_target()
        (target / BOOTSTRAP_MARKER_FILE).write_text(
            '[repo]\nmodule_dir = "m"\nlanguages = ["python", "cobol"]\nfeatures = ["lint", "telepathy"]\n'
        )
        languages, features, module_dir = read_bootstrap_marker(target, self.manifest) or (None, None, None)
        self.assertEqual(languages, {"python"})
        self.assertEqual(features, {"lint"})

    def test_read_marker_maps_a_former_feature_name(self) -> None:
        """custom_toolchains was renamed to host_toolchains; vendor_toolchains is
        a new feature, so the old name brings only the host toolchains."""
        target = self._fresh_target()
        (target / BOOTSTRAP_MARKER_FILE).write_text(
            '[repo]\nmodule_dir = "m"\nlanguages = ["java"]\nfeatures = ["custom_toolchains", "lint"]\n'
        )
        _, features, _ = read_bootstrap_marker(target, self.manifest) or (None, None, None)
        self.assertEqual(features, {"host_toolchains", "lint"})

    def test_read_marker_from_before_a_split_adds_the_new_feature(self) -> None:
        """publish_images was a part of publish: a repo from before the split
        keeps its images, with or without an inventory in its marker."""
        target = self._fresh_target()
        self._scaffold_into(target, {"python", "go"}, features={"publish", "publish_images"})
        marker = target / BOOTSTRAP_MARKER_FILE
        old = marker.read_text().replace('features = ["publish", "publish_images"]', 'features = ["publish"]')
        for text in (old, old.split("[files]")[0]):
            marker.write_text(text)
            _, features, _ = read_bootstrap_marker(target, self.manifest) or (None, None, None)
            self.assertEqual(features, {"publish", "publish_images"})

    def test_read_marker_absent_or_malformed_is_none(self) -> None:
        target = self._fresh_target()
        self.assertIsNone(read_bootstrap_marker(target, self.manifest))
        (target / BOOTSTRAP_MARKER_FILE).write_text("this is not valid toml = = =")
        self.assertIsNone(read_bootstrap_marker(target, self.manifest))

    def test_fingerprint_ignores_the_line_ends_of_text(self) -> None:
        target = self._fresh_target()
        target.mkdir(exist_ok=True)

        def fingerprint(content: bytes) -> str | None:
            (target / "file").write_bytes(content)
            return file_fingerprint(target / "file")

        self.assertEqual(fingerprint(b"a\r\nb\r\n"), fingerprint(b"a\nb\n"))
        self.assertNotEqual(fingerprint(b"\0a\r\n"), fingerprint(b"\0a\n"))

    def test_inventory_round_trips(self) -> None:
        """Files, a symlink and a path that needs quoting all come back; a
        listed path that is not on disk is left out."""
        target = self._fresh_target()
        (target / "tools").mkdir()
        (target / "tools" / "a.txt").write_bytes(b"alpha\n")
        # Windows does not permit a quote in a file name.
        odd = "odd name.txt" if os.name == "nt" else 'odd "name".txt'
        (target / odd).write_bytes(b"quoted\n")
        (target / "link").symlink_to("tools/a.txt")
        rels = ["tools/a.txt", odd, "link", "never/written.txt"]
        write_bootstrap_marker(target, "modules", {"python"}, set(), files=rels)

        inventory = read_bootstrap_inventory(target)
        self.assertEqual(
            inventory,
            {
                "tools/a.txt": "sha256:" + hashlib.sha256(b"alpha\n").hexdigest(),
                odd: "sha256:" + hashlib.sha256(b"quoted\n").hexdigest(),
                "link": "symlink:tools/a.txt",
            },
        )
        # The selection still reads back beside the new table.
        self.assertEqual(read_bootstrap_marker(target, self.manifest), ({"python"}, set(), "modules"))

    def test_inventory_absent_from_an_older_marker_is_none(self) -> None:
        """None means "nothing recorded", which an empty table does not."""
        target = self._fresh_target()
        self.assertIsNone(read_bootstrap_inventory(target))
        write_bootstrap_marker(target, "modules", {"python"}, set())
        self.assertIsNone(read_bootstrap_inventory(target))
        write_bootstrap_marker(target, "modules", {"python"}, set(), files=[])
        self.assertEqual(read_bootstrap_inventory(target), {})

    def test_rebootstrap_refreshes_the_inventory(self) -> None:
        """A re-bootstrap re-records fingerprints, so an edit inside a
        user-managed region shows up as that file's new fingerprint."""
        target = self._fresh_target()
        self._scaffold_into(target, {"python"})
        before = read_bootstrap_inventory(target) or {}
        bi = target / ".bazelignore"
        bi.write_text(bi.read_text().replace("# --- END user-managed ---", "data\n# --- END user-managed ---", 1))

        self._scaffold_into(target, {"python"})
        after = read_bootstrap_inventory(target) or {}
        self.assertEqual(set(after), set(before))
        self.assertNotEqual(after[".bazelignore"], before[".bazelignore"])
        self.assertEqual(after[".bazelignore"], file_fingerprint(bi))


class TestOrphans(_ScaffoldHarness):
    """Files an earlier run recorded that the starter no longer ships."""

    def _plant(self, target: Path, rel: str, content: str = "left behind\n") -> None:
        """Make *rel* look like a file the previous run managed: on disk, and in
        the recorded inventory — which is all a dropped starter file is."""
        path = target / rel
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(content)
        inventory = read_bootstrap_inventory(target) or {}
        write_bootstrap_marker(
            target, "modules", {"python"}, set(), files=[*inventory, rel], orphans=read_bootstrap_orphans(target)
        )

    def test_clean_rebootstrap_has_no_orphans(self) -> None:
        target = self._fresh_target()
        self.assertEqual(self._scaffold_into(target, {"python"}).orphans, {})
        self.assertEqual(self._scaffold_into(target, {"python"}).orphans, {})
        self.assertEqual(read_bootstrap_orphans(target), {})

    def test_dropped_file_is_reported_and_recorded(self) -> None:
        target = self._fresh_target()
        self._scaffold_into(target, {"python"})
        self._plant(target, "tools/python/patches/old.patch")

        result = self._scaffold_into(target, {"python"})
        self.assertEqual(set(result.orphans), {"tools/python/patches/old.patch"})
        self.assertNotIn("tools/python/patches/old.patch", result.files)
        self.assertEqual(read_bootstrap_orphans(target), result.orphans)
        self.assertNotIn("tools/python/patches/old.patch", read_bootstrap_inventory(target) or {})

    def test_orphan_is_carried_until_it_is_dealt_with(self) -> None:
        """The second run's [files] no longer lists it; [orphans] must."""
        target = self._fresh_target()
        self._scaffold_into(target, {"python"})
        self._plant(target, "tools/python/old.bzl")
        self._scaffold_into(target, {"python"})

        again = self._scaffold_into(target, {"python"})
        self.assertEqual(set(again.orphans), {"tools/python/old.bzl"})

        (target / "tools/python/old.bzl").unlink()  # the user removed it by hand
        self.assertEqual(self._scaffold_into(target, {"python"}).orphans, {})
        self.assertEqual(read_bootstrap_orphans(target), {})

    def test_modified_is_judged_against_the_recorded_fingerprint(self) -> None:
        target = self._fresh_target()
        self._scaffold_into(target, {"python"})
        self._plant(target, "tools/python/old.bzl", "as the tool left it\n")
        orphans = self._scaffold_into(target, {"python"}).orphans
        recorded = orphans["tools/python/old.bzl"]
        self.assertEqual(orphan_status(target, "tools/python/old.bzl", recorded), "unmodified")

        (target / "tools/python/old.bzl").write_text("edited since\n")
        self.assertEqual(orphan_status(target, "tools/python/old.bzl", recorded), "modified locally")
        # A later run keeps the fingerprint the tool recorded, not the edited one.
        self.assertEqual(self._scaffold_into(target, {"python"}).orphans["tools/python/old.bzl"], recorded)

    def test_a_file_that_ships_again_stops_being_an_orphan(self) -> None:
        target = self._fresh_target()
        self._scaffold_into(target, {"python"})
        shipped = "tools/python/pyproject.toml"
        inventory = read_bootstrap_inventory(target) or {}
        write_bootstrap_marker(
            target, "modules", {"python"}, set(), files=list(inventory), orphans={shipped: inventory[shipped]}
        )
        self.assertEqual(self._scaffold_into(target, {"python"}).orphans, {})

    def test_module_dir_is_never_reported(self) -> None:
        target = self._fresh_target()
        self._scaffold_into(target, {"python"})
        self._plant(target, "modules/app/BUILD")
        self.assertEqual(self._scaffold_into(target, {"python"}).orphans, {})

    def test_deselected_owner_files_left_on_disk_are_orphans(self) -> None:
        """Declining the deselected-owner prompt leaves them behind; they are
        still files the tool wrote and no longer manages."""
        target = self._fresh_target()
        self._scaffold_into(target, {"python", "rust"})
        orphans = self._scaffold_into(target, {"python"}).orphans  # rust dropped, nothing pruned
        self.assertIn("tools/rust/Cargo.toml", orphans)
        self.assertFalse(any(rel.startswith("tools/python/") for rel in orphans))

    def test_vendor_files_of_a_custom_toolchains_repo_become_orphans(self) -> None:
        """A repo bootstrapped when custom_toolchains also had the vendor
        toolchains re-bootstraps as host_toolchains only: the vendor files stay
        as they are on disk, and --prune can delete them."""
        target = self._fresh_target()
        langs = {"java", "cpp"}
        self._scaffold_into(target, langs, features={"vendor_toolchains"})
        # Turn it into the marker of the old starter, which knew one feature only.
        write_bootstrap_marker(target, "modules", langs, {"custom_toolchains"}, files=read_bootstrap_inventory(target))
        edited = target / "tools/java/toolchains/remote_corretto_toolchains.bzl"
        edited.write_text(edited.read_text() + "# my pin\n")

        detected = detect_repo(target, self.manifest)
        if detected is None:
            self.fail("expected detect_repo to recognize the scaffolded repo")
        self.assertEqual(detected.features, {"host_toolchains"})
        self.assertEqual(compute_prune_set(self.manifest, langs, detected.features, langs, detected.features), set())

        result = self._scaffold_into(target, langs, features=detected.features)
        vendor_files = {
            "tools/java/toolchains/local_corretto_toolchains.bzl",
            "tools/java/toolchains/local_corretto_toolchains_setup.ps1",
            "tools/java/toolchains/local_corretto_toolchains_setup.sh",
            "tools/java/toolchains/remote_corretto_toolchains.bzl",
        }
        self.assertEqual(set(result.orphans), vendor_files)
        self.assertTrue(edited.read_text().endswith("# my pin\n"), "an orphan must not be rewritten")
        rel = edited.relative_to(target).as_posix()
        self.assertEqual(orphan_status(target, rel, result.orphans[rel]), "modified locally")
        self.assertNotIn("corretto", (target / ".bazelrc").read_text())
        self.assertNotIn("corretto", (target / "tools/java/java_segment.MODULE.bazel").read_text())

        removed = prune_orphans(target, prunable_orphans(result.orphans, [], include_unverified=False))
        self.assertEqual(set(removed), vendor_files)
        self.assertTrue((target / "tools/java/toolchains/host_jdk_discovery.bzl").is_file())
        self.assertEqual(self._scaffold_into(target, langs, features=detected.features).orphans, {})

    def test_prune_spares_what_the_user_just_declined_to_delete(self) -> None:
        paths = ["tools/rust/Cargo.toml", "tools/rust/sub/x.bzl", "tools/rusty.bzl", ".rustfmt.toml", "old.patch"]
        orphans = dict.fromkeys(paths, "sha256:0")
        declined = ["tools/rust", ".rustfmt.toml"]
        self.assertEqual(
            prunable_orphans(orphans, declined, include_unverified=False), ["old.patch", "tools/rusty.bzl"]
        )
        self.assertEqual(prunable_orphans(orphans, [], include_unverified=False), sorted(paths))

    def test_prune_orphans_removes_the_directories_it_empties(self) -> None:
        target = self._fresh_target()
        self._scaffold_into(target, {"python"})
        self._plant(target, "tools/python/patches/deep/old.patch")
        self._plant(target, "tools/python/old.bzl")

        removed = prune_orphans(target, ["tools/python/patches/deep/old.patch", "tools/python/old.bzl", "gone.txt"])
        self.assertEqual(removed, ["tools/python/old.bzl", "tools/python/patches/deep/old.patch"])
        self.assertFalse((target / "tools/python/patches").exists(), "emptied directories should go")
        self.assertTrue((target / "tools/python/pyproject.toml").is_file(), "a directory with content stays")


class TestFirstRunInference(_ScaffoldHarness):
    """A repo bootstrapped before the inventory existed: infer once, from disk."""

    def _predating_repo(self) -> Path:
        """A scaffolded repo whose marker has no [files], as older ones do."""
        target = self._fresh_target()
        self._scaffold_into(target, {"python"})
        write_bootstrap_marker(target, "modules", {"python"}, set())
        return target

    def test_stray_file_in_a_tool_directory_is_an_unverified_orphan(self) -> None:
        target = self._predating_repo()
        (target / "tools/python/patches").mkdir()
        (target / "tools/python/patches/old.patch").write_text("dropped by the starter, or the user's\n")

        result = self._scaffold_into(target, {"python"})
        self.assertEqual(result.orphans, {"tools/python/patches/old.patch": UNVERIFIED})
        self.assertEqual(read_bootstrap_orphans(target), result.orphans)
        self.assertEqual(orphan_status(target, "tools/python/patches/old.patch", UNVERIFIED), UNVERIFIED)

    def test_only_directories_the_scaffold_writes_into_are_examined(self) -> None:
        target = self._predating_repo()
        for rel in ("stray_at_root.txt", "modules/app/BUILD", "tools/mytool/run.sh", "tools/rust/Cargo.toml"):
            (target / rel).parent.mkdir(parents=True, exist_ok=True)
            (target / rel).write_text("not the tool's business\n")
        self.assertEqual(self._scaffold_into(target, {"python"}).orphans, {})

    def test_files_the_repo_ignores_are_not_candidates(self) -> None:
        target = self._predating_repo()
        (target / "tools/python/__pycache__").mkdir()
        (target / "tools/python/__pycache__/x.cpython-314.pyc").write_text("debris\n")
        self.assertEqual(self._scaffold_into(target, {"python"}).orphans, {})

    def test_inference_happens_once(self) -> None:
        """The first run records an inventory; after that the answer is exact."""
        target = self._predating_repo()
        self._scaffold_into(target, {"python"})
        (target / "tools/python/added_later.py").write_text("the user's\n")
        self.assertEqual(self._scaffold_into(target, {"python"}).orphans, {})

    def test_an_unverified_orphan_is_carried_like_any_other(self) -> None:
        target = self._predating_repo()
        (target / "tools/python/old.bzl").write_text("x\n")
        self._scaffold_into(target, {"python"})
        self.assertEqual(self._scaffold_into(target, {"python"}).orphans, {"tools/python/old.bzl": UNVERIFIED})

    def test_a_fresh_target_infers_nothing(self) -> None:
        """No marker means not a bootstrapped repo: whatever is there is the user's."""
        target = self._fresh_target()
        (target / "tools/python").mkdir(parents=True)
        (target / "tools/python/mine.py").write_text("x\n")
        self.assertEqual(self._scaffold_into(target, {"python"}).orphans, {})

    def test_prune_takes_unverified_orphans_only_file_by_file(self) -> None:
        orphans = {"tools/python/old.bzl": UNVERIFIED, "tools/python/dropped.patch": "sha256:0"}
        self.assertEqual(prunable_orphans(orphans, [], include_unverified=False), ["tools/python/dropped.patch"])
        self.assertEqual(prunable_orphans(orphans, [], include_unverified=True), sorted(orphans))


class TestIgnoredFilesStayBehind(_ScaffoldHarness):
    """A directory copy ships what git does not ignore, not the checkout's debris."""

    def _git_checkout(self) -> Path:
        repo = self._fresh_target()
        for args in (["init", "-q"], ["config", "user.email", "t@example.invalid"], ["config", "user.name", "t"]):
            subprocess.run(["git", "-C", str(repo), *args], check=True, capture_output=True)  # noqa: S603, S607
        (repo / ".gitignore").write_text("__pycache__/\n*.pyc\n")
        (repo / "tools/x/tests/__pycache__").mkdir(parents=True)
        (repo / "tools/x/tracked.py").write_text("tracked\n")
        (repo / "tools/x/tests/test_x.py").write_text("tracked\n")
        (repo / "tools/x/tests/__pycache__/test_x.cpython-314.pyc").write_text("debris\n")
        (repo / "tools/x/stray.pyc").write_text("debris\n")
        subprocess.run(["git", "-C", str(repo), "add", "-A"], check=True, capture_output=True)  # noqa: S603, S607
        subprocess.run(["git", "-C", str(repo), "commit", "-q", "-m", "init"], check=True, capture_output=True)  # noqa: S603, S607
        (repo / "tools/x/work_in_progress.py").write_text("untracked, not ignored\n")
        return repo

    def test_unignored_files_are_tracked_plus_unignored_untracked(self) -> None:
        repo = self._git_checkout()
        self.assertEqual(
            unignored_files(repo, "tools/x"),
            {"tools/x/tracked.py", "tools/x/tests/test_x.py", "tools/x/work_in_progress.py"},
        )

    def test_outside_a_git_checkout_nothing_is_filtered(self) -> None:
        self.assertIsNone(unignored_files(self._fresh_target(), "tools/x"))

    def test_directory_copy_leaves_ignored_files_behind(self) -> None:
        repo = self._git_checkout()
        kept = unignored_files(repo, "tools/x") or set()
        dst = self._fresh_target() / "x"
        shutil.copytree(repo / "tools/x", dst, ignore=_make_ignore(set(), {repo / rel for rel in kept}))
        copied = {path.relative_to(dst).as_posix() for path in dst.rglob("*") if path.is_file()}
        self.assertEqual(copied, {"tracked.py", "tests/test_x.py", "work_in_progress.py"})
        self.assertFalse((dst / "tests/__pycache__").exists(), "a directory with only debris should not be created")

    def test_without_a_keep_set_everything_is_copied(self) -> None:
        repo = self._git_checkout()
        dst = self._fresh_target() / "x"
        shutil.copytree(repo / "tools/x", dst, ignore=_make_ignore(set()))
        self.assertTrue((dst / "stray.pyc").is_file())


class TestGitRepository(_ScaffoldHarness):
    """The target gets a repository of its own only when none holds it already."""

    def _git(self, repo: Path, *args: str) -> str:
        command = ["git", "-C", str(repo), "-c", "user.name=t", "-c", "user.email=t@example.invalid", *args]
        return subprocess.run(command, check=True, capture_output=True, text=True).stdout.strip()  # noqa: S603

    def _outer_repo(self) -> Path:
        repo = self._fresh_target()
        self._git(repo, "init", "-q", "-b", "trunk")
        (repo / ".gitignore").write_text("scratch/\n")
        self._git(repo, "add", ".")
        self._git(repo, "-c", "commit.gpgsign=false", "commit", "-q", "-m", "init")
        return repo

    def test_directory_outside_a_repository_is_initialised(self) -> None:
        target = self._fresh_target() / "new"
        self._scaffold_into(target, {"python"})
        self.assertTrue((target / ".git").is_dir())
        self.assertEqual(self._git(target, "symbolic-ref", "--short", "HEAD"), "main")

    def test_subdirectory_of_a_repository_gets_no_nested_one(self) -> None:
        repo = self._outer_repo()
        self._scaffold_into(repo / "sub", {"python"})
        self.assertFalse((repo / "sub/.git").exists())
        # With an empty nested repository this command fails.
        self._git(repo, "add", "-A")
        self.assertIn("sub/MODULE.bazel", self._git(repo, "ls-files").splitlines())

    def test_subdirectory_of_a_linked_worktree_gets_no_nested_one(self) -> None:
        repo = self._outer_repo()
        worktree = self._fresh_target() / "worktree"
        self._git(repo, "worktree", "add", "-q", str(worktree))
        self._scaffold_into(worktree / "sub", {"python"})
        self.assertFalse((worktree / "sub/.git").exists())

    def test_directory_that_the_repository_ignores_gets_its_own(self) -> None:
        repo = self._outer_repo()
        self._scaffold_into(repo / "scratch/new", {"python"})
        self.assertTrue((repo / "scratch/new/.git").is_dir())

    def test_root_of_a_repository_is_left_as_it_is(self) -> None:
        repo = self._outer_repo()
        head = self._git(repo, "rev-parse", "HEAD")
        self._scaffold_into(repo, {"python"})
        self.assertEqual(self._git(repo, "rev-parse", "HEAD"), head)
        self.assertEqual(self._git(repo, "symbolic-ref", "--short", "HEAD"), "trunk")

    def _repo_with(self, *names: str, file_mode: str) -> Path:
        repo = self._fresh_target()
        self._git(repo, "init", "-q")
        self._git(repo, "config", "core.fileMode", file_mode)
        for name in names:
            (repo / name).write_bytes(b"content\n")
        return repo

    def test_scripts_are_executable_where_git_cannot_see_it(self) -> None:
        starter = self._repo_with("run.sh", "data.txt", file_mode="false")
        self._git(starter, "update-index", "--add", "data.txt", "--chmod=+x", "run.sh")

        target = self._repo_with("run.sh", "data.txt", file_mode="false")
        mark_executables(starter, target, ["run.sh", "data.txt", "not_there.sh"])
        self.assertEqual(self._git(target, "ls-files", "--stage")[:6], "100755")
        self.assertEqual(self._git(target, "ls-files"), "run.sh")

        # A script that has the mark stays as the user has it in the index.
        (target / "run.sh").write_bytes(b"a change that is not staged\n")
        mark_executables(starter, target, ["run.sh"])
        self.assertEqual(self._git(target, "show", ":run.sh"), "content")

        sees_it = self._repo_with("run.sh", file_mode="true")
        mark_executables(starter, sees_it, ["run.sh"])
        self.assertEqual(self._git(sees_it, "ls-files"), "")


class TestFeatureRemovers(_ScaffoldHarness):
    """feature_remover_commands — which deselected features get a teardown pass."""

    def test_lint_and_publish_have_removers(self) -> None:
        cmds = dict(feature_remover_commands({"lint", "publish"}))
        self.assertIn("-lint_remove", cmds.get("lint", ""))
        self.assertIn("-publish_remove", cmds.get("publish", ""))

    def test_no_removed_features_no_commands(self) -> None:
        self.assertEqual(feature_remover_commands(set()), [])


if __name__ == "__main__":
    unittest.main()
