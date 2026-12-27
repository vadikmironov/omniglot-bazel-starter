"""Scaffolding correctness tests — all 63 non-empty language subsets.

For each of the 63 non-empty subsets of {python, cpp, rust, java, go, js},
scaffolds a repository into a temporary directory and verifies:
  - Core files are always present
  - Language-specific files are present if selected
  - Composite files are present and correctly filtered
  - Excluded files are never present
  - Name substitution is applied
  - No section markers remain in output
  - modules/ and .git/ directories exist
"""

import itertools
import json
import os
import re
import shutil
import tempfile
import unittest
from pathlib import Path

from bootstrap.manifest import (
    BOOTSTRAP_MARKER_FILE,
    BootstrapManifest,
    effective_excluded_files,
    effective_languages,
    file_fingerprint,
    load_manifest,
    read_bootstrap_inventory,
    read_bootstrap_marker,
    resolve_files,
)
from bootstrap.processor import has_user_region
from bootstrap.scaffolder import _is_text_file, scaffold_repo

LANGUAGES = ["python", "cpp", "rust", "java", "go", "js"]
TEST_REPO_NAME = "test_repo"
TEST_MODULE_DIR = "modules"

# ── Content markers per language in key composite files ──────────────

# MODULE.bazel: include() lines that reference language segments
MODULE_SEGMENT_MARKERS: dict[str, str] = {
    "python": "python_segment.MODULE.bazel",
    "cpp": "cpp_segment.MODULE.bazel",
    "rust": "rust_segment.MODULE.bazel",
    "java": "java_segment.MODULE.bazel",
    "go": "go_segment.MODULE.bazel",
    "js": "js_segment.MODULE.bazel",
}

# MODULE.bazel: LLVM segment (shared by cpp and java)
LLVM_SEGMENT_MARKER = "llvm_segment.MODULE.bazel"

# tools/format/BUILD: format_multirun parameters per language
# Note: cpp uses 'cc = "' (the format_multirun cc= parameter) rather than
# "clang-format" because the java sh_binary also references clang-format
# as a data dependency (the LLVM binary is shared).
FORMAT_PARAM_MARKERS: dict[str, str] = {
    "python": "format:ruff",
    "cpp": 'cc = "//tools/cpp/llvm',
    "rust": "rustfmt",
    "java": "clang_format_wrapper",
    "go": "gofumpt",
    "js": 'javascript = ":prettier"',
}

# Palantir markers that must be absent from all output
PALANTIR_MARKERS = [
    "PalantirJavaFormatWrapper",
    "palantir-java-format",
]

# Labels in a MODULE file that name a *file* in this repo — Bazel opens each
# at module resolution, so a scaffold that lacks one fails before the first
# build. Override `patches` lists, include()d segments, use_repo_rule() .bzl
# files and http_archive `build_file`s. Each match yields (package, name).
_MODULE_PATCHES_RE = re.compile(r"patches\s*=\s*\[(.*?)\]", re.DOTALL)
_MODULE_LABEL_RE = re.compile(r'"//([^":]*):([^"]+)"')
_MODULE_FILE_LABEL_RES = (
    re.compile(r'include\(\s*"//([^":]*):([^"]+)"'),
    re.compile(r'use_repo_rule\(\s*"//([^":]*):([^"]+)"'),
    re.compile(r'build_file\s*=\s*"//([^":]*):([^"]+)"'),
)


def _module_file_labels(content: str) -> set[tuple[str, str]]:
    """(package, name) for every repo-file label *content* references."""
    labels: set[tuple[str, str]] = set()
    for block in _MODULE_PATCHES_RE.finditer(content):
        labels.update(_MODULE_LABEL_RE.findall(block.group(1)))
    for pattern in _MODULE_FILE_LABEL_RES:
        labels.update(pattern.findall(content))
    return labels


# A repository that a .bazelrc option names, as `@repo//` or `@@repo//`.
_BAZELRC_REPO_RE = re.compile(r"(?<![\w@])@@?([A-Za-z0-9_.+~-]+)//")
# A repository that a MODULE file makes visible: a bazel_dep name or repo_name,
# a repo rule's name, or a use_repo() argument.
_MODULE_REPO_NAME_RE = re.compile(r"\b(?:name|repo_name)\s*=\s*\"([^\"]+)\"")
_MODULE_USE_REPO_RE = re.compile(r"use_repo\(([^)]*)\)", re.S)
# The package of an absolute label in a BUILD or .bzl file.
_PACKAGE_LABEL_RE = re.compile(r"\"//(?!visibility:|conditions:)([\w/.-]+)[:\"]")

# The files that ship only with publish_images.
_PUBLISH_IMAGES_FILES = (
    "tools/publish/IMAGE_PUBLISH_SPEC.md",
    "tools/publish/docker_login_helper.py",
    "tools/publish/lang/image_publish_defs.bzl",
    "tools/publish/patches",
    "tools/publish/publish_segment.MODULE.bazel",
    "tools/publish/tests/test_docker_login_helper.py",
    "tools/publish/tests/test_image_push.py",
)


def _visible_repos(target: Path) -> set[str]:
    """Repository names the scaffold's MODULE files make visible, plus Bazel's own."""
    repos = {"bazel_tools"}
    for module_file in [target / "MODULE.bazel", *target.rglob("*.MODULE.bazel")]:
        content = "\n".join(line.split("#", 1)[0] for line in module_file.read_text().splitlines())
        repos.update(_MODULE_REPO_NAME_RE.findall(content))
        for call in _MODULE_USE_REPO_RE.finditer(content):
            repos.update(re.findall(r"\"([^\"]+)\"", call.group(1)))
    return repos


def _find_source_root() -> Path:
    """Locate the monorepo root by walking up from this test file."""
    # __file__ is at <repo>/tools/bootstrap/tests/test_scaffolder.py
    return Path(__file__).resolve().parents[3]


class TestScaffolder(unittest.TestCase):
    """Base class with shared setup and assertion helpers."""

    source_root: Path
    manifest: BootstrapManifest

    @classmethod
    def setUpClass(cls) -> None:
        cls.source_root = _find_source_root()
        manifest_path = cls.source_root / "tools" / "bootstrap" / "bootstrap_manifest.toml"
        cls.manifest = load_manifest(manifest_path)

    def _scaffold(
        self,
        selected: set[str],
        module_dir: str = TEST_MODULE_DIR,
        features: set[str] | None = None,
    ) -> Path:
        """Scaffold into a temp directory, return path. Registers cleanup."""
        features = features or set()
        tmp = Path(tempfile.mkdtemp(prefix=f"bootstrap_test_{'_'.join(sorted(selected))}_"))
        self.addCleanup(shutil.rmtree, tmp, True)
        resolved = resolve_files(self.manifest, selected, features)
        scaffold_repo(
            source_root=self.source_root,
            target_path=tmp,
            repo_name=TEST_REPO_NAME,
            module_dir=module_dir,
            selected_languages=selected,
            selected_features=features,
            manifest=self.manifest,
            resolved=resolved,
        )
        return tmp

    # ── File presence/absence ────────────────────────────────────────

    def _assert_core_files_present(self, target: Path) -> None:
        """Every core file from the manifest must exist in the target."""
        for f in self.manifest.core_files:
            path = target / f
            self.assertTrue(
                path.exists() or path.is_symlink(),
                f"core file missing: {f}",
            )

    def _assert_language_files(self, target: Path, selected: set[str], features: set[str] | None = None) -> None:
        """Language config files are present iff the language is selected AND the
        file is not feature-conditionally excluded (e.g. .pmd.xml needs lint)."""
        features = features or set()
        excluded = effective_excluded_files(self.manifest, features)
        for lang, config in self.manifest.languages.items():
            for f in config.files:
                path = target / f
                if lang in selected and f not in excluded:
                    self.assertTrue(path.exists(), f"{f} missing (selected {lang})")
                else:
                    self.assertFalse(path.exists(), f"{f} present (unselected {lang} or feature-gated)")

    def _assert_language_directories(self, target: Path, selected: set[str]) -> None:
        """Language tool directories are present if the language is selected.

        Directories that house composite files may be created as a side effect
        of composite file processing; these are excluded from the absence check.
        """
        # Identify language directories that may legitimately be created by an
        # individually-routed file (composite or language file) given the current
        # selection. Always-on composite files count unconditionally; tagged
        # composite/language files count only when one of their languages is
        # selected, so a shard shared across languages (e.g. tools/cpp's LLVM
        # segment, shared by cpp,java) doesn't trip the absence check when only
        # one owner is selected — while an unrelated selection still verifies
        # the directory stays absent.
        all_dirs = [d for cfg in self.manifest.languages.values() for d in cfg.directories]

        def _dirs_for(files: list[str]) -> set[str]:
            return {d for f in files for d in all_dirs if f.startswith(d + "/")}

        housed_dirs: set[str] = _dirs_for(self.manifest.composite_files)
        for tag, files in {**self.manifest.composite_language_files, **self.manifest.language_files}.items():
            if any(t in selected for t in tag.split(",")):
                housed_dirs |= _dirs_for(files)

        for lang, config in self.manifest.languages.items():
            for d in config.directories:
                path = target / d
                if lang in selected:
                    self.assertTrue(path.is_dir(), f"dir {d} missing (selected {lang})")
                elif d not in housed_dirs:
                    self.assertFalse(path.exists(), f"dir {d} present (unselected {lang})")

    def _assert_composite_files_present(self, target: Path) -> None:
        """All composite files must exist in the target."""
        for f in self.manifest.composite_files:
            if f not in self.manifest.excluded_files:
                self.assertTrue((target / f).exists(), f"composite file missing: {f}")

    def _assert_excluded_files_absent(self, target: Path) -> None:
        """Excluded files must never be present."""
        for f in self.manifest.excluded_files:
            self.assertFalse((target / f).exists(), f"excluded file present: {f}")

    def _assert_setup_present(self, target: Path) -> None:
        """The Bazelisk installer (a core directory) ships for every selection."""
        self.assertTrue(
            (target / "tools" / "setup" / "install_bazelisk.sh").exists(),
            "tools/setup/install_bazelisk.sh missing",
        )

    def _assert_conditional_root_configs(self, target: Path, selected: set[str]) -> None:
        """.clang-format ships only for C++/Java; .pre-commit-config.yaml only for Python."""
        clang = target / ".clang-format"
        if {"cpp", "java"} & selected:
            self.assertTrue(clang.exists(), ".clang-format missing with cpp/java")
        else:
            self.assertFalse(clang.exists(), ".clang-format present without cpp/java")

        precommit = target / ".pre-commit-config.yaml"
        if "python" in selected:
            self.assertTrue(precommit.exists(), ".pre-commit-config.yaml missing with python")
        else:
            self.assertFalse(precommit.exists(), ".pre-commit-config.yaml present without python")

    def _assert_js_wiring(self, target: Path, selected: set[str]) -> None:
        """The js root configs and the js wiring in the always-shipped files are
        present with js and absent without it. No electron feature here, so
        nothing of it may show."""
        js = "js" in selected
        for rel in ("pnpm-workspace.yaml", "REPO.bazel", ".prettierignore"):
            self.assertEqual((target / rel).exists(), js, f"{rel} present={not js} with js={js}")
        self.assertEqual("npm_link_all_packages" in (target / "BUILD").read_text(), js, "root BUILD npm link")
        self.assertEqual("node_modules/" in (target / ".gitignore").read_text(), js, ".gitignore node_modules")
        readme = (target / "README.md").read_text()
        self.assertEqual("## JavaScript and TypeScript" in readme, js, "README js section")
        self.assertEqual("bazel run //tools/js:pnpm_lock" in readme, js, "README pnpm lock command")
        self.assertFalse((target / "tools" / "electron").exists(), "tools/electron leaked without the feature")
        self.assertNotIn("electron", (target / "MODULE.bazel").read_text().lower())
        self.assertNotIn("### Electron", readme)
        self.assertNotIn("eslint", readme.lower(), "ESLint text leaked without the lint feature")
        if not js:
            return

        # The root package.json has the tools of the starter only, and each root
        # package that a shipped file names is among them.
        root_packages = json.loads((target / "package.json").read_text())
        self.assertEqual(set(root_packages), {"private", "devDependencies"})
        self.assertEqual(set(root_packages["devDependencies"]), {"prettier", "typescript"})
        named = set()
        for path in target.rglob("*"):
            if path.is_file() and path.suffix in {".bzl", ".bazel", ""} and ".git" not in path.parts:
                text = path.read_text()
                named.update(re.findall(r'"//:node_modules/([^"]+)"', text))
                named.update(re.findall(r'"@npm//:([^":]+)/package_json\.bzl"', text))
        self.assertTrue(named, "the rules of the starter should name their root packages")
        self.assertTrue(named <= set(root_packages["devDependencies"]), f"not in package.json: {sorted(named)}")

        # Bazel accepts repo() only as the first statement of REPO.bazel, so the
        # region for it must stay above the starter's own statement.
        repo_bazel = (target / "REPO.bazel").read_text()
        self.assertTrue(has_user_region(repo_bazel), "REPO.bazel missing user-managed region")
        self.assertLess(repo_bazel.index("END user-managed"), repo_bazel.index("ignore_directories("))

        workspace = (target / "pnpm-workspace.yaml").read_text()
        self.assertTrue(has_user_region(workspace), "pnpm-workspace.yaml missing user-managed region")
        self.assertIn("minimumReleaseAge:", workspace)
        # The lint package and the setting for its formatter need the lint feature.
        self.assertNotIn("tools/lint", workspace)
        self.assertNotIn("packageExtensions", workspace)
        # The starter's package directories are above the region, so a
        # re-bootstrap can refresh them; allowBuilds is inside, for the repo.
        self.assertLess(workspace.index("  - tools/js/tests\n"), workspace.index("BEGIN user-managed"))
        self.assertLess(workspace.index("/*\n"), workspace.index("BEGIN user-managed"))
        self.assertLess(workspace.index("BEGIN user-managed"), workspace.index("allowBuilds:"))
        self.assertLess(workspace.index("allowBuilds:"), workspace.index("END user-managed"))
        self.assertTrue((target / "tools" / "js" / "tests" / "package.json").is_file())

        # Prettier skips the Maven lock only where there is one.
        ignore = (target / ".prettierignore").read_text()
        self.assertTrue(has_user_region(ignore), ".prettierignore missing user-managed region")
        self.assertEqual("tools/java/maven_install.json" in ignore, "java" in selected)
        self.assertFalse(ignore.startswith("\n"), ".prettierignore starts with a blank line")

    def _assert_readme_generated(self, target: Path, selected: set[str], features: set[str]) -> None:
        """A starter README is generated with a preserved user-managed intro and
        sections gated to the selection."""
        readme = target / "README.md"
        self.assertTrue(readme.exists(), "README.md not generated")
        content = readme.read_text()
        self.assertIn("## Install Bazelisk", content)  # always present
        self.assertNotIn("{{code_dir}}", content, "README code-dir token not substituted")
        self.assertTrue(has_user_region(content), "README.md missing user-managed region")
        # Pre-commit section gated by python; Publishing gated by the publish feature.
        self.assertEqual("## Pre-commit Hooks" in content, "python" in selected)
        self.assertEqual("## Publishing" in content, "publish" in features)

    # ── Content correctness ──────────────────────────────────────────

    def _assert_no_markers(self, target: Path) -> None:
        """No BEGIN/END section marker lines remain in any generated file.

        Covers the ``#``, ``//`` and ``<!--`` comment forms and ``lang:`` / ``feature:`` /
        ``exclude`` predicates — the ``//`` + ``feature:`` cases matter for the
        gazelle ``.go`` files, whose markers a directory copy would have leaked.
        The ``user-managed`` region is deliberately not matched (it survives).
        """
        for path in target.rglob("*"):
            if not path.is_file() or path.is_symlink():
                continue
            try:
                content = path.read_text()
            except (UnicodeDecodeError, PermissionError):
                continue
            rel = path.relative_to(target)
            for kind in ("BEGIN", "END"):
                self.assertNotRegex(
                    content,
                    rf"(?:#|//|<!--)\s*---\s*{kind}\s+(?:lang:|feature:|exclude)",
                    f"{kind} section marker in {rel}",
                )

    def _assert_module_labels_resolve(self, target: Path) -> None:
        """Every repo-file label in a rendered MODULE file exists in the scaffold.

        A section that survives filtering can still name a file the manifest
        never ships — an override patch under a tool dir that is enumerated
        file-by-file, say. The source repo is whole, so only a scaffold shows
        the gap, and Bazel reports it as a missing package on the very first
        command. Both the file and its package's BUILD must be present.
        """
        module_files = [target / "MODULE.bazel", *sorted(target.rglob("*.MODULE.bazel"))]
        for module_file in module_files:
            rel = module_file.relative_to(target)
            for package, name in sorted(_module_file_labels(module_file.read_text())):
                self.assertTrue(
                    (target / package / name).is_file(),
                    f"{rel} references //{package}:{name} but {package}/{name} is not shipped",
                )
                self.assertTrue(
                    any((target / package / b).is_file() for b in ("BUILD", "BUILD.bazel")),
                    f"{rel} references //{package}:{name} but {package} has no BUILD file",
                )

    def _assert_bazelrc_repos_resolve(self, target: Path) -> None:
        """Every repository the scaffold's .bazelrc names is visible to it.

        A .bazelrc line kept for one language can name a module that only another
        language brings in. Bazel then rejects the whole config on its first use,
        for example `--config=gcc_hermetic` with `No repository visible as
        '@rules_rust'` in a C++ scaffold without Rust.
        """
        bazelrc = target / ".bazelrc"
        if not bazelrc.is_file():
            return
        visible = _visible_repos(target)
        for num, line in enumerate(bazelrc.read_text().splitlines(), 1):
            for repo in _BAZELRC_REPO_RE.findall(line.split("#", 1)[0]):
                self.assertIn(
                    repo, visible, f".bazelrc:{num} names @{repo}, which this scaffold does not have: {line.strip()}"
                )

    def _assert_name_substitution(self, target: Path) -> None:
        """omniglot-bazel-starter must be replaced with the test repo name."""
        module_bazel = target / "MODULE.bazel"
        content = module_bazel.read_text()
        self.assertNotIn("omniglot-bazel-starter", content, "MODULE.bazel still has omniglot-bazel-starter")
        self.assertIn(TEST_REPO_NAME, content, "MODULE.bazel missing test_repo name")

        bazelignore = target / ".bazelignore"
        if bazelignore.exists():
            content = bazelignore.read_text()
            self.assertNotIn(
                "omniglot-bazel-starter",
                content,
                ".bazelignore still has omniglot-bazel-starter",
            )

    def _assert_module_bazel_content(self, target: Path, selected: set[str]) -> None:
        """MODULE.bazel has include() lines only for selected languages."""
        content = (target / "MODULE.bazel").read_text()
        for lang, marker in MODULE_SEGMENT_MARKERS.items():
            if lang in selected:
                self.assertIn(marker, content, f"MODULE.bazel missing {lang} segment")
            else:
                self.assertNotIn(marker, content, f"MODULE.bazel has unselected {lang} segment")

        def only_with(langs: set[str], shipped: bool, what: str) -> None:
            self.assertEqual(shipped, bool(langs & selected), f"{what}: must ship only with {langs}")

        only_with({"cpp", "java", "rust"}, LLVM_SEGMENT_MARKER in content, "LLVM segment")
        only_with({"cpp", "java", "rust"}, (target / "tools/cpp/BUILD").exists(), "//tools/cpp")
        only_with({"cpp", "java"}, (target / "tools/cpp/llvm/BUILD").exists(), "//tools/cpp/llvm")

        bazelrc = (target / ".bazelrc").read_text()
        only_with({"cpp", "rust"}, "use_libtool_on_macos=false" in bazelrc, "the archiver on macOS")
        only_with({"go"}, "@rules_go//go/config:pure" in bazelrc, "Go without cgo")

        self.assertIn("//tools/glibc:defs.bzl%glibc_aspect", bazelrc)
        self.assertTrue((target / "tools/glibc/defs.bzl").exists(), "//tools/glibc missing")
        self.assertTrue(os.access(target / "tools/glibc/check.sh", os.X_OK), "check.sh is not executable")

    def _assert_format_build_content(self, target: Path, selected: set[str]) -> None:
        """tools/format/BUILD has format_multirun params only for selected."""
        content = (target / "tools" / "format" / "BUILD").read_text()
        for lang, marker in FORMAT_PARAM_MARKERS.items():
            if lang in selected:
                self.assertIn(marker, content, f"format/BUILD missing {lang} param")
            else:
                self.assertNotIn(marker, content, f"format/BUILD has unselected {lang} param")

    def _assert_palantir_excluded(self, target: Path) -> None:
        """Palantir-related content must be absent from source and config files.

        Lock files (e.g. maven_install.json) are skipped because they are
        generated artifacts that will be re-pinned after scaffolding.
        """
        skip_names = {"maven_install.json"}
        for path in target.rglob("*"):
            if not path.is_file() or path.is_symlink():
                continue
            if path.name in skip_names:
                continue
            try:
                content = path.read_text()
            except (UnicodeDecodeError, PermissionError):
                continue
            rel = path.relative_to(target)
            for marker in PALANTIR_MARKERS:
                self.assertNotIn(marker, content, f"Palantir content in {rel}")

    # ── Structure ────────────────────────────────────────────────────

    def _assert_modules_dir(self, target: Path, module_dir: str = TEST_MODULE_DIR) -> None:
        """Placeholder code directory exists and is empty."""
        modules = target / module_dir
        self.assertTrue(modules.is_dir(), f"{module_dir}/ dir missing")
        contents = list(modules.iterdir())
        self.assertEqual(contents, [], f"{module_dir}/ not empty: {contents}")

    def _assert_git_init(self, target: Path) -> None:
        """.git/ directory exists."""
        self.assertTrue((target / ".git").is_dir(), ".git/ dir missing")

    def _assert_publish_toml_content(self, target: Path, module_dir: str = TEST_MODULE_DIR) -> None:
        """Bootstrapped .publish.toml carries the chosen path_patterns and
        omits the example-app component_sets/components entries."""
        content = (target / ".publish.toml").read_text()
        self.assertIn(f'path_patterns = ["{module_dir}/**"]', content)
        self.assertNotIn("[component_sets.", content)
        self.assertNotIn("[components]", content)
        # No stray //modules/... references from the stripped example apps.
        self.assertNotIn(f"//{module_dir}/", content)

    def _assert_publish_absent(self, target: Path) -> None:
        """Publish feature off: no tools/publish dir, no .publish.toml, no include."""
        self.assertFalse((target / "tools" / "publish").exists(), "tools/publish/ leaked into non-publish scaffold")
        self.assertFalse((target / ".publish.toml").exists(), ".publish.toml leaked into non-publish scaffold")
        module_bazel = (target / "MODULE.bazel").read_text()
        self.assertNotIn("publish_segment.MODULE.bazel", module_bazel)
        # Root BUILD must not reference any publish-only labels or exports.
        self.assertNotIn("tools/publish", (target / "BUILD").read_text(), "tools/publish leaked into root BUILD")
        # .bazelrc must not reference any tools/publish/ paths (e.g. credential_helper),
        # otherwise Bazel warns on every fetch about a missing helper script.
        self.assertNotIn("tools/publish/", (target / ".bazelrc").read_text())
        # user.bazelrc.template would otherwise document publish flags that point at nothing.
        self.assertNotIn(
            "tools/publish",
            (target / "user.bazelrc.template").read_text(),
            "tools/publish leaked into user.bazelrc.template",
        )
        # .ruff.toml per-file-ignores for tools/publish/ would target nonexistent paths.
        ruff_path = target / ".ruff.toml"
        if ruff_path.exists():
            self.assertNotIn("tools/publish/", ruff_path.read_text(), "tools/publish/ leaked into .ruff.toml")

    def _assert_publish_present(self, target: Path) -> None:
        """Publish feature on: tools/publish dir, .publish.toml, generator present."""
        self.assertTrue((target / "tools" / "publish").is_dir(), "tools/publish/ missing from publish scaffold")
        self.assertTrue((target / ".publish.toml").exists(), ".publish.toml missing from publish scaffold")
        self.assertIn('name = "publish_gen"', (target / "BUILD").read_text())
        # A label of a package that the selection does not ship breaks `bazel build //...`.
        publish = target / "tools" / "publish"
        for path in [*publish.rglob("BUILD"), *publish.rglob("*.bzl")]:
            code = "\n".join(line.split("#", 1)[0] for line in path.read_text().splitlines())
            for package in _PACKAGE_LABEL_RE.findall(code):
                self.assertTrue((target / package / "BUILD").is_file(), f"{path.relative_to(target)}: //{package}")

    def _assert_lint_absent(self, target: Path) -> None:
        """Lint feature off: no tools/lint/gazelle dir, no lint_gen rule."""
        self.assertFalse(
            (target / "tools" / "lint" / "gazelle").exists(), "tools/lint/gazelle/ leaked into non-lint scaffold"
        )
        self.assertNotIn('name = "lint_gen"', (target / "BUILD").read_text())

    def _assert_lint_present(self, target: Path) -> None:
        """Lint feature on: tools/lint/gazelle dir, lint_gen rule present."""
        self.assertTrue(
            (target / "tools" / "lint" / "gazelle").is_dir(), "tools/lint/gazelle/ missing from lint scaffold"
        )
        self.assertIn('name = "lint_gen"', (target / "BUILD").read_text())

    def _assert_lint_off_clean(self, target: Path, selected: set[str]) -> None:
        """Lint feature off: no analyzer aspects, deps, or wiring leak in.

        Per-language config files (.pmd.xml, .nogo_config.json, …) are covered by
        _assert_language_files; this focuses on the composite-file gating.
        """
        # Linter aspect definitions/binaries are lint-owned — never present otherwise.
        self.assertFalse((target / "tools" / "lint" / "linters.bzl").exists(), "linters.bzl leaked without lint")
        self.assertFalse((target / "tools" / "lint" / "BUILD").exists(), "tools/lint/BUILD leaked without lint")
        # No nogo rule in root BUILD.
        self.assertNotIn("nogo", (target / "BUILD").read_text(), "nogo rule leaked into root BUILD")
        if "python" in selected:
            req = (target / "tools" / "python" / "pyproject.toml").read_text()
            for tool in ("ruff", "bandit", "ty"):
                self.assertNotIn(tool, req, f"{tool} leaked into pyproject.toml without lint")
            self.assertIn("pre-commit", req, "pre-commit should remain (not lint-only)")
            ruff = (target / ".ruff.toml").read_text()
            self.assertIn("line-length", ruff, ".ruff.toml should keep its formatter config")
            self.assertNotIn("[lint]", ruff, ".ruff.toml [lint] block leaked without lint")
        if "java" in selected:
            seg = (target / "tools" / "java" / "java_segment.MODULE.bazel").read_text()
            self.assertNotIn("pmd-core", seg, "PMD dep leaked without lint")
            self.assertNotIn("spotbugs", seg, "SpotBugs dep leaked without lint")
            self.assertIn("log4j-core", seg, "log4j (general logging dep) should remain")
        if "go" in selected:
            self.assertNotIn(
                "go_sdk.nogo",
                (target / "tools" / "go" / "go_segment.MODULE.bazel").read_text(),
                "nogo registration leaked without lint",
            )

    # ── Combined assertion runner ────────────────────────────────────

    def _assert_scaffold_correct(self, selected: set[str]) -> None:
        """Run all assertions for a given language subset (no features)."""
        target = self._scaffold(selected)

        # File presence
        self._assert_core_files_present(target)
        self._assert_language_files(target, selected)
        self._assert_language_directories(target, selected)
        self._assert_composite_files_present(target)
        self._assert_excluded_files_absent(target)
        self._assert_setup_present(target)
        self._assert_conditional_root_configs(target, selected)
        self._assert_js_wiring(target, selected)
        self._assert_readme_generated(target, selected, set())

        # Content correctness
        self._assert_no_markers(target)
        self._assert_module_labels_resolve(target)
        self._assert_bazelrc_repos_resolve(target)
        self._assert_name_substitution(target)
        self._assert_module_bazel_content(target, selected)
        self._assert_format_build_content(target, selected)
        self._assert_palantir_excluded(target)
        # known-first-party = ["bootstrap"] is bootstrap-tool-specific; must never ship.
        # Match the quoted package token so the bare word "bootstrap" in the
        # user-managed seed comment ("Preserved across re-bootstrap.") is not a
        # false positive.
        if "python" in selected:
            self.assertNotIn(
                '"bootstrap"',
                (target / ".ruff.toml").read_text(),
                ".ruff.toml leaked bootstrap-tool first-party",
            )
            # questionary is the bootstrap CLI's own dep; scaffolded repos shouldn't pull it.
            self.assertNotIn(
                "questionary",
                (target / "tools" / "python" / "pyproject.toml").read_text(),
                "pyproject.toml leaked bootstrap-tool dep questionary",
            )
        # Publish + lint features are opt-in; default subsets must NOT ship them.
        self._assert_publish_absent(target)
        self._assert_lint_absent(target)
        self._assert_lint_off_clean(target, selected)

        # Structure
        self._assert_modules_dir(target)
        self._assert_git_init(target)

    def test_written_files_have_the_line_ends_of_unix(self) -> None:
        target = self._scaffold({"cpp", "python"}, features={"lint"})
        for rel in ("MODULE.bazel", ".bazelrc", "README.md", BOOTSTRAP_MARKER_FILE):
            self.assertNotIn(b"\r\n", (target / rel).read_bytes(), rel)

    def test_module_dir_override(self) -> None:
        """A non-default *module_dir* renames the placeholder and rewrites
        the path_patterns convention in the bootstrapped .publish.toml."""
        target = self._scaffold({"python", "go"}, module_dir="services", features={"publish"})
        self._assert_modules_dir(target, module_dir="services")
        self.assertFalse((target / "modules").exists(), "default modules/ dir should not be created")
        self._assert_publish_toml_content(target, module_dir="services")

    def test_module_dir_override_rewrites_pnpm_packages(self) -> None:
        """A non-default *module_dir* is tracked in the package list of
        pnpm-workspace.yaml, so pnpm finds a package.json under the renamed dir."""
        target = self._scaffold({"js"}, module_dir="services")
        workspace = (target / "pnpm-workspace.yaml").read_text()
        self.assertIn("  - services/*\n", workspace)
        self.assertNotIn("modules/", workspace)
        default = (self._scaffold({"js"}) / "pnpm-workspace.yaml").read_text()
        self.assertIn("  - modules/*\n", default)

    def test_module_dir_override_rewrites_bazelrc_analyzer_scope(self) -> None:
        """A non-default *module_dir* is tracked in .bazelrc's gcc_analyzer
        per_file_copt, so -fanalyzer still scopes to first-party C++. The line
        is template content (not a user-managed region), so a literal `modules/`
        could not be hand-fixed permanently — re-bootstrap would clobber it."""
        target = self._scaffold({"cpp"}, module_dir="services")
        bazelrc = (target / ".bazelrc").read_text()
        self.assertIn("--per_file_copt=services/", bazelrc)
        self.assertNotIn("--per_file_copt=modules/", bazelrc)

    def test_publish_feature_with_go(self) -> None:
        """Publish + Go selected: full publish stack ships."""
        target = self._scaffold({"go"}, features={"publish"})
        self._assert_publish_present(target)
        self._assert_publish_toml_content(target)
        # tools/publish/gazelle/ should ship when Go is selected.
        self.assertTrue((target / "tools" / "publish" / "gazelle").is_dir())

    def test_publish_feature_auto_promotes_go(self) -> None:
        """Selecting publish without Go pulls Go in via the feature's requires."""
        # The CLI does the promotion, but resolve_files honors it directly too.
        target = self._scaffold({"python"} | {"go"}, features={"publish"})
        self._assert_publish_present(target)
        # Go segment is present because publish requires go.
        module_bazel = (target / "MODULE.bazel").read_text()
        self.assertIn("go_segment.MODULE.bazel", module_bazel)

    def test_publish_images_feature(self) -> None:
        """Only publish_images brings the image rules, their modules and settings."""
        for features in ({"publish"}, {"publish_images"}):
            with self.subTest(features=features):
                target = self._scaffold({"python", "go"}, features=features)
                self._assert_publish_present(target)
                images = "publish_images" in features
                shipped = {rel: (target / rel).exists() for rel in _PUBLISH_IMAGES_FILES}
                self.assertEqual(shipped, dict.fromkeys(_PUBLISH_IMAGES_FILES, images))
                for rel, text in (
                    ("MODULE.bazel", "publish_segment.MODULE.bazel"),
                    (".publish.toml", "image_app_prefix"),
                    (".publish.toml", "[image_bases]"),
                    ("tools/publish/BUILD", "docker_login_helper"),
                    ("tools/publish/BUILD", "image_platform"),
                    ("tools/publish/tests/BUILD", "image"),
                    ("tools/publish/gazelle/lang.go", "p.images = true"),
                    ("README.md", "container images"),
                ):
                    self.assertEqual(text in (target / rel).read_text(), images, f"{rel}: {text}")

    def test_publish_github_feature(self) -> None:
        """Only publish_github brings the release workflow, and with it all of publish."""
        for features in ({"publish"}, {"publish_github"}):
            with self.subTest(features=features):
                target = self._scaffold({"python", "go"}, features=features)
                self._assert_publish_present(target)
                workflow = target / ".github/workflows/release.yml"
                self.assertEqual(workflow.exists(), "publish_github" in features)

    def test_lint_feature_with_go(self) -> None:
        """Lint feature selected with Go: gazelle subdir + lint_gen rule ship."""
        target = self._scaffold({"go"}, features={"lint"})
        self._assert_lint_present(target)

    def test_lint_feature_without_go_in_selection(self) -> None:
        """Selecting lint without Go pulls Go in via the feature's requires."""
        target = self._scaffold({"python"} | {"go"}, features={"lint"})
        self._assert_lint_present(target)
        module_bazel = (target / "MODULE.bazel").read_text()
        self.assertIn("go_segment.MODULE.bazel", module_bazel)

    def test_publish_does_not_imply_lint(self) -> None:
        """Selecting only publish must not ship the lint gazelle subdir."""
        target = self._scaffold({"go"}, features={"publish"})
        self._assert_publish_present(target)
        self._assert_lint_absent(target)
        self._assert_lint_off_clean(target, {"go"})

    def test_lint_feature_full_stack(self) -> None:
        """Lint on: analyzer aspects, deps, configs, and gazelle all ship."""
        target = self._scaffold({"python", "java", "go"}, features={"lint"})
        self._assert_lint_present(target)
        self.assertTrue((target / "tools" / "lint" / "linters.bzl").exists())
        self.assertTrue((target / "tools" / "lint" / "BUILD").exists())
        # Python analyzers: deps, aspect wiring, configs.
        req = (target / "tools" / "python" / "pyproject.toml").read_text()
        for tool in ("ruff", "bandit", "ty"):
            self.assertIn(tool, req)
        self.assertTrue((target / "ty.toml").exists())
        self.assertIn("[lint]", (target / ".ruff.toml").read_text())
        # Java analyzers: deps + rulesets.
        seg = (target / "tools" / "java" / "java_segment.MODULE.bazel").read_text()
        self.assertIn("pmd-core", seg)
        self.assertIn("spotbugs", seg)
        self.assertTrue((target / ".pmd.xml").exists())
        self.assertTrue((target / ".spotbugs-exclude.xml").exists())
        # Go analyzer: nogo registration + rule + config.
        self.assertIn("go_sdk.nogo", (target / "tools" / "go" / "go_segment.MODULE.bazel").read_text())
        self.assertIn("nogo", (target / "BUILD").read_text())
        self.assertTrue((target / ".nogo_config.json").exists())

    def test_profiling_feature_on(self) -> None:
        """Profiling on: the runner ships and every wiring block lands."""
        target = self._scaffold({"rust", "go", "python"}, features={"profiling"})
        self.assertTrue((target / "tools" / "profile" / "BUILD").exists())
        self.assertTrue((target / "tools" / "profile" / "src" / "profiling" / "cli.py").exists())
        self.assertTrue((target / "tools" / "profile" / "gazelle" / "rust.go").exists())
        # Generated bench targets depend on the criterion Profiler, so it has to
        # ship with the feature — the workloads it is exercised by do not.
        criterion_pprof = target / "tools" / "profile" / "criterion_pprof"
        self.assertTrue((criterion_pprof / "BUILD").exists())
        self.assertTrue((criterion_pprof / "criterion_pprof.rs").exists())
        self.assertTrue((criterion_pprof / "criterion_pprof_test.rs").exists())
        # python is in the base selection, so its generator ships too.
        self.assertTrue((target / "tools" / "profile" / "gazelle" / "python.go").exists())
        # cpp/java are not selected: their generators must be pruned from
        # the tools/profile directory copy, not shipped raw with markers.
        self.assertFalse((target / "tools" / "profile" / "gazelle" / "cpp.go").exists())
        self.assertFalse((target / "tools" / "profile" / "gazelle" / "java.go").exists())
        # The runner's test is filtered with the runner: it must not keep
        # pinning helpers that engine.py no longer defines.
        self.assertNotIn("_jmh_args", (target / "tools" / "profile" / "tests" / "test_engine.py").read_text())
        self.assertIn("profile_gen", (target / "BUILD").read_text())
        self.assertIn("build:profile", (target / ".bazelrc").read_text())
        self.assertIn("inferno", (target / "tools" / "rust" / "Cargo.toml").read_text())
        self.assertIn("gen_binaries", (target / "tools" / "rust" / "rust_segment.MODULE.bazel").read_text())
        # pb2folded links the pprof library, so a profiling scaffold needs the
        # dep even without cpp (which additionally runs pprof's CLI as a tool).
        self.assertIn("github.com/google/pprof", (target / "go.mod").read_text())
        self.assertIn(
            "com_github_google_pprof",
            (target / "tools" / "go" / "go_segment.MODULE.bazel").read_text(),
        )
        self.assertNotIn("tool github.com/google/pprof", (target / "go.mod").read_text())
        self.assertIn("/profile-out/", (target / ".gitignore").read_text())
        self.assertIn("## Profiling", (target / "README.md").read_text())
        self._assert_no_markers(target)

    def test_profiling_feature_with_cpp(self) -> None:
        """Profiling + cpp: the C++ capture wiring ships marker-filtered."""
        target = self._scaffold({"rust", "go", "python", "cpp"}, features={"profiling"})
        self.assertTrue((target / "tools" / "profile" / "gazelle" / "cpp.go").exists())
        self.assertIn("google_benchmark", (target / ".bazelrc").read_text())
        self.assertIn("gperftools", (target / "tools" / "cpp" / "cpp_3rd_party_dependencies.MODULE.bazel").read_text())
        self.assertIn("tool github.com/google/pprof", (target / "go.mod").read_text())
        self.assertIn(
            "com_github_google_pprof",
            (target / "tools" / "go" / "go_segment.MODULE.bazel").read_text(),
        )
        engine = (target / "tools" / "profile" / "src" / "profiling" / "engine.py").read_text()
        self.assertIn("google_benchmark", engine)
        self.assertIn("PROFILE_PPROF", (target / "tools" / "profile" / "BUILD").read_text())
        self._assert_no_markers(target)

    def test_profiling_feature_with_java(self) -> None:
        """Profiling + java: the Java capture wiring ships marker-filtered."""
        target = self._scaffold({"rust", "go", "python", "java"}, features={"profiling"})
        self.assertTrue((target / "tools" / "profile" / "gazelle" / "java.go").exists())
        self.assertIn("jmh", (target / "tools" / "java" / "java_segment.MODULE.bazel").read_text())
        profile_build = (target / "tools" / "profile" / "BUILD").read_text()
        self.assertIn("jfrconv", profile_build)
        self.assertIn("jmh_annprocess", profile_build)
        engine = (target / "tools" / "profile" / "src" / "profiling" / "engine.py").read_text()
        self.assertIn("_jmh_args", engine)
        self.assertIn("_jmh_args", (target / "tools" / "profile" / "tests" / "test_engine.py").read_text())
        self._assert_no_markers(target)

    def test_profiling_feature_off(self) -> None:
        """Profiling off: no tools/profile dir and no wiring leaks anywhere."""
        target = self._scaffold({"rust", "go", "python"})
        self.assertFalse((target / "tools" / "profile").exists())
        self.assertNotIn("build:profile", (target / ".bazelrc").read_text())
        self.assertNotIn("inferno", (target / "tools" / "rust" / "Cargo.toml").read_text())
        self.assertNotIn("gen_binaries", (target / "tools" / "rust" / "rust_segment.MODULE.bazel").read_text())
        self.assertNotIn("github.com/google/pprof", (target / "go.mod").read_text())
        self.assertNotIn("com_github_google_pprof", (target / "tools" / "go" / "go_segment.MODULE.bazel").read_text())
        self.assertNotIn("/profile-out/", (target / ".gitignore").read_text())
        self.assertNotIn("## Profiling", (target / "README.md").read_text())

    def test_lint_gazelle_section_filtered(self) -> None:
        """The gazelle extension is section-filtered, not raw-copied.

        Regression for the directory-copy leak: with rust+go+lint, only the
        rust generator ships, the multi-language files have their cpp/java/python
        blocks (and all markers) stripped, and BUILD srcs lists only present
        files. Other languages' generators are absent (not emptied stubs).
        """
        target = self._scaffold({"rust", "go"}, features={"lint"})
        gazelle = target / "tools" / "lint" / "gazelle"
        self.assertTrue(gazelle.is_dir())

        # Single-language generators: only the selected language's file ships.
        self.assertTrue((gazelle / "rust.go").exists(), "rust.go missing for rust+lint")
        for absent in ("cpp.go", "java.go", "python.go", "js.go"):
            self.assertFalse((gazelle / absent).exists(), f"{absent} leaked for a non-{absent[:-3]} repo")
        # Marker-free contract + multi-language files always ship with lint.
        for present in ("lang.go", "kinds.go", "generate.go", "BUILD"):
            self.assertTrue((gazelle / present).exists(), f"{present} missing from lint scaffold")

        # No section markers survive in any gazelle file (covers // + feature:).
        self._assert_no_markers(target)

        # BUILD srcs must reference only the files that shipped. Match the quoted
        # srcs form ("rust.go") so the descriptive header comment — which lists
        # every generator by name — doesn't give a false positive.
        build = (gazelle / "BUILD").read_text()
        self.assertIn('"rust.go"', build)
        for absent in ("cpp.go", "java.go", "python.go", "js.go"):
            self.assertNotIn(f'"{absent}"', build, f"{absent} still listed in gazelle BUILD srcs")
        # No ESLint without js.
        self.assertFalse((target / "tools" / "lint" / "package.json").exists())
        self.assertFalse((target / "tools" / "lint" / "eslint.config.mjs").exists())
        self.assertNotIn("eslint", (target / "tools" / "lint" / "linters.bzl").read_text())
        self.assertNotIn("eslint", (target / "tools" / "lint" / "BUILD").read_text())

    def test_lint_feature_with_js(self) -> None:
        """Lint + js: the ESLint package, config, binary, aspect and generator
        ship, and the pnpm workspace has the lint package."""
        target = self._scaffold({"js", "go"}, features={"lint"})
        lint = target / "tools" / "lint"
        package = (lint / "package.json").read_text()
        for name in ('"eslint"', '"typescript-eslint"', '"@eslint/js"', '"typescript": "npm:@typescript/typescript6@'):
            self.assertIn(name, package)
        config = (lint / "eslint.config.mjs").read_text()
        self.assertTrue(has_user_region(config), "eslint.config.mjs missing user-managed region")
        self.assertIn("eslint_test = lint_test(aspect = eslint)", (lint / "linters.bzl").read_text())
        build = (lint / "BUILD").read_text()
        self.assertIn("eslint_bin.eslint_binary(", build)
        self.assertIn('name = "eslint_config"', build)
        self.assertTrue((lint / "gazelle" / "js.go").is_file())
        self.assertIn('"js.go"', (lint / "gazelle" / "BUILD").read_text())
        self.assertIn('kindEslintTest = "eslint_test"', (lint / "gazelle" / "kinds.go").read_text())
        workspace = (target / "pnpm-workspace.yaml").read_text()
        self.assertIn("  - tools/lint\n", workspace)
        self.assertIn("packageExtensions:", workspace)
        # Starter-owned entries: above the user-managed region.
        self.assertLess(workspace.index("  - tools/lint\n"), workspace.index("BEGIN user-managed"))
        self.assertIn("eslint.config.mjs", (target / "README.md").read_text())
        # The fixtures that CI lints in the starter do not ship.
        self.assertFalse((lint / "fixtures").exists())
        self._assert_no_markers(target)
        self._assert_module_labels_resolve(target)

        # js without lint has none of it; the 63 subsets check the workspace file.
        off = self._scaffold({"js"})
        self.assertFalse((off / "tools" / "lint").exists())

    def test_lint_generator_is_whole_for_every_language_selection(self) -> None:
        """With lint on, the generator that a scaffold gets must be a whole Go
        package for each selection of languages: what one file uses, another
        shipped file defines. A marker in the wrong place breaks this only in a
        scaffold, and only for some selections. lint adds go, so the 32
        selections of the other five languages are all there are.
        """
        generators = {"cpp": "cpp.go", "rust": "rust.go", "java": "java.go", "python": "python.go", "js": "js.go"}
        others = sorted(generators)
        for size in range(len(others) + 1):
            for combo in itertools.combinations(others, size):
                languages = {"go", *combo}
                with self.subTest(languages=sorted(languages)):
                    target = self._scaffold(languages, features={"lint"})
                    lint = target / "tools" / "lint"
                    gazelle = lint / "gazelle"
                    sources = {path.name: path.read_text() for path in gazelle.glob("*.go")}

                    # One generator file for each selected language, and no other.
                    expected = {"lang.go", "kinds.go", "generate.go"} | {generators[lang] for lang in combo}
                    self.assertEqual(set(sources), expected)
                    # The go_library lists the files that shipped, and only them.
                    build = "\n".join(line.split("#", 1)[0] for line in (gazelle / "BUILD").read_text().splitlines())
                    self.assertEqual(set(re.findall(r'"(\w+\.go)"', build)), expected)

                    everything = "\n".join(sources.values())
                    # Each generator that generate.go calls is defined.
                    called = set(re.findall(r"\b(generate\w+)\(args\)", sources["generate.go"]))
                    defined = set(re.findall(r"^func (generate\w+)\(", everything, re.MULTILINE))
                    self.assertTrue(called <= defined, f"generate.go calls {sorted(called - defined)}, not defined")
                    # Each kind constant that a file uses is defined, and none is dead.
                    kinds = dict(re.findall(r'^\s*(kind\w+)\s*=\s*"(\w+)"', sources["kinds.go"], re.MULTILINE))
                    used = set(re.findall(r"\bkind[A-Z]\w+\b", everything))
                    self.assertEqual(used, set(kinds))
                    for const in kinds:
                        self.assertGreaterEqual(sources["kinds.go"].count(const), 3, f"{const} not in kinds and loads")
                    # linters.bzl defines each test that the generator can emit.
                    linters = (lint / "linters.bzl").read_text()
                    for test_kind in kinds.values():
                        self.assertRegex(
                            linters, rf"(?m)^(def {test_kind}\(|{test_kind} = )", f"{test_kind} not in linters.bzl"
                        )
                    self.assertEqual(
                        set(re.findall(r"(?m)^(?:def )?(\w+_test)(?:\(| = )", linters)), set(kinds.values())
                    )

                    # ESLint needs npm packages, which only a js scaffold has.
                    js = "js" in languages
                    self.assertEqual("@npm" in (lint / "BUILD").read_text(), js)
                    self.assertEqual("eslint" in linters, js)
                    for rel in ("package.json", "eslint.config.mjs"):
                        self.assertEqual((lint / rel).exists(), js, rel)
                    self._assert_no_markers(target)

    def test_go_import_paths_substituted(self) -> None:
        """Go sources get the module-name substitution like BUILD/go.mod.

        Regression for the strict-deps break: the shared vocab imports
        //tools/gazelle/directives by its full module path, so if .go files are
        skipped by substitution the import keeps the old `omniglot-bazel-starter`
        prefix while its BUILD importpath becomes the new repo name — and the dep
        no longer resolves. Both must carry TEST_REPO_NAME and neither the source.
        """
        target = self._scaffold({"go"}, features={"lint", "publish"})
        vocab_go = (target / "tools" / "gazelle" / "vocab" / "vocab.go").read_text()
        self.assertIn(f"{TEST_REPO_NAME}/tools/gazelle/directives", vocab_go)
        self.assertNotIn("omniglot-bazel-starter", vocab_go)
        # The importpath in BUILD must match the now-substituted import.
        directives_build = (target / "tools" / "gazelle" / "directives" / "BUILD").read_text()
        self.assertIn(f'importpath = "{TEST_REPO_NAME}/tools/gazelle/directives"', directives_build)
        # The lint generator that imports it must agree too.
        lang_go = (target / "tools" / "lint" / "gazelle" / "lang.go").read_text()
        self.assertIn(f"{TEST_REPO_NAME}/tools/gazelle/directives", lang_go)
        self.assertNotIn("omniglot-bazel-starter", lang_go)

    def test_remote_cache_feature_gating(self) -> None:
        """remote_cache toggles the BuildBuddy wiring in .bazelrc, the
        user.bazelrc.template API-key block, and the README section."""
        on = self._scaffold({"go"}, features={"remote_cache"})
        self.assertIn("build:remote-cache --remote_cache=", (on / ".bazelrc").read_text())
        self.assertIn("x-buildbuddy-api-key", (on / "user.bazelrc.template").read_text())
        self.assertIn("## Remote Cache (BuildBuddy)", (on / "README.md").read_text())
        # try-import of user.bazelrc is language-core, not cache-gated — always present.
        self.assertIn("try-import %workspace%/user.bazelrc", (on / ".bazelrc").read_text())

        off = self._scaffold({"go"})
        bazelrc = (off / ".bazelrc").read_text()
        self.assertNotIn("build:remote-cache", bazelrc, "remote-cache config leaked without feature")
        self.assertNotIn("build:ci", bazelrc, "ci config leaked without remote_cache feature")
        self.assertIn("try-import %workspace%/user.bazelrc", bazelrc, "user.bazelrc try-import should remain")
        self.assertNotIn("x-buildbuddy-api-key", (off / "user.bazelrc.template").read_text())
        self.assertNotIn("## Remote Cache (BuildBuddy)", (off / "README.md").read_text())

    def test_electron_feature_gating(self) -> None:
        """electron ships tools/electron, the archive segment include in
        MODULE.bazel and the README section; a js scaffold without it has none."""
        on = self._scaffold({"js"}, features={"electron"})
        self.assertTrue((on / "tools" / "electron" / "defs.bzl").is_file())
        self.assertIn("electron_segment.MODULE.bazel", (on / "MODULE.bazel").read_text())
        self.assertIn("### Electron", (on / "README.md").read_text())

        off = self._scaffold({"js"})
        self.assertFalse((off / "tools" / "electron").exists())
        self.assertNotIn("electron", (off / "MODULE.bazel").read_text())
        self.assertNotIn("### Electron", (off / "README.md").read_text())

    def test_rules_pkg_ships_with_electron_or_publish(self) -> None:
        """The two features use rules_pkg, so its section in MODULE.bazel ships
        with each of them, one time, and not without them."""
        for features, count in ((set(), 0), ({"electron"}, 1), ({"publish"}, 1), ({"electron", "publish"}, 1)):
            with self.subTest(features=features):
                target = self._scaffold({"go", "js"}, features=features)
                module = (target / "MODULE.bazel").read_text()
                self.assertEqual(module.count('bazel_dep(name = "rules_pkg"'), count)

    def test_shipped_js_files_are_text_for_the_repo_rename(self) -> None:
        """The repo rename skips a file whose type it does not know as text, so
        each js and electron file that ships must be of a known type. An image
        has no name in it."""
        target = self._scaffold({"js"}, features={"electron"})
        root_files = {"package.json", "pnpm-lock.yaml", "pnpm-workspace.yaml", "REPO.bazel", ".prettierignore"}
        shipped = [
            rel
            for rel in read_bootstrap_inventory(target) or {}
            if (rel in root_files or rel.startswith(("tools/js/", "tools/electron/")))
            and not rel.endswith((".ico", ".png"))
        ]
        self.assertTrue(root_files <= set(shipped))
        self.assertTrue(any(rel.endswith(".tsx") for rel in shipped))
        for rel in shipped:
            self.assertTrue(_is_text_file(target / rel), f"{rel} would keep the starter's name")

    def test_electron_feature_promotes_js(self) -> None:
        """electron requires js: selecting it alone ships the js language."""
        languages = effective_languages(self.manifest, set(), {"electron"})
        self.assertEqual(languages, {"js"})

        languages = effective_languages(self.manifest, {"python"}, {"electron"})
        target = self._scaffold(languages, features={"electron"})
        module_bazel = (target / "MODULE.bazel").read_text()
        for segment in ("python_segment", "js_segment", "electron_segment"):
            self.assertIn(f"{segment}.MODULE.bazel", module_bazel)
        for rel in ("package.json", "pnpm-lock.yaml", "pnpm-workspace.yaml", "tools/js/defs.bzl"):
            self.assertTrue((target / rel).is_file(), f"{rel} missing: electron did not bring js in")
        self._assert_no_markers(target)
        self._assert_module_labels_resolve(target)

    def test_ruff_publish_ignores_need_lint_and_publish(self) -> None:
        """The .ruff.toml publish per-file-ignores require lint AND publish (AND tag)."""
        both = self._scaffold({"python", "go"}, features={"lint", "publish"})
        self.assertIn("tools/publish/src/mint", (both / ".ruff.toml").read_text())
        lint_only = self._scaffold({"python", "go"}, features={"lint"})
        self.assertNotIn("tools/publish", (lint_only / ".ruff.toml").read_text())

    def test_publish_without_lint_gates_ruff_test(self) -> None:
        """publish on / lint off: tools/publish/BUILD ships but its ruff_test is gated."""
        target = self._scaffold({"go"}, features={"publish"})
        build = (target / "tools" / "publish" / "BUILD").read_text()
        self.assertNotIn("ruff_test", build)
        self.assertNotIn("linters.bzl", build)

    def test_profiling_without_lint_gates_clippy_test(self) -> None:
        """profiling on / lint off: criterion_pprof ships but its clippy_test is gated."""
        target = self._scaffold({"rust", "go", "python"}, features={"profiling"})
        build = (target / "tools" / "profile" / "criterion_pprof" / "BUILD").read_text()
        self.assertIn("rust_library", build)
        self.assertNotIn("clippy_test", build)
        self.assertNotIn("linters.bzl", build)

    def test_readme_sections_gated_by_features(self) -> None:
        """README Publishing/lint sections track the selected features; the Go
        lock-refresh command appears, the Python one does not."""
        target = self._scaffold({"python", "go"}, features={"publish"})
        content = (target / "README.md").read_text()
        self.assertIn("## Pre-commit Hooks", content)  # python selected
        self.assertIn("## Publishing", content)  # publish feature on
        self.assertNotIn("test_tag_filters=lint", content)  # lint feature off
        # Per-language lock-refresh lines are gated by language.
        self.assertIn("//tools/python:lock.update", content)  # python
        self.assertIn("@rules_go//go -- mod tidy", content)  # go
        self.assertNotIn("CARGO_BAZEL_REPIN", content)  # rust not selected
        self.assertNotIn("//tools/js:pnpm_lock", content)  # js not selected

        lint_target = self._scaffold({"go"}, features={"lint"})
        self.assertIn("test_tag_filters=lint", (lint_target / "README.md").read_text())

    def test_readme_user_region_preserved_on_rescaffold(self) -> None:
        """Re-scaffolding refreshes the README baseline but carries the user's
        edited intro region forward via the user-managed splice."""
        target = self._scaffold({"go"})
        readme = target / "README.md"
        readme.write_text(
            "# placeholder\n\n<!-- --- BEGIN user-managed --- -->\nMY CUSTOM INTRO\n<!-- --- END user-managed --- -->\n"
        )
        resolved = resolve_files(self.manifest, {"go"})
        scaffold_repo(
            source_root=self.source_root,
            target_path=target,
            repo_name=TEST_REPO_NAME,
            module_dir=TEST_MODULE_DIR,
            selected_languages={"go"},
            selected_features=set(),
            manifest=self.manifest,
            resolved=resolved,
        )
        content = readme.read_text()
        self.assertIn("MY CUSTOM INTRO", content)  # user intro preserved
        self.assertNotIn("Describe your project here", content)  # seed replaced
        self.assertIn("## Install Bazelisk", content)  # baseline refreshed

    _VENDOR_FILES = (
        "tools/java/toolchains/local_corretto_toolchains.bzl",
        "tools/java/toolchains/local_corretto_toolchains_setup.ps1",
        "tools/java/toolchains/local_corretto_toolchains_setup.sh",
        "tools/java/toolchains/remote_corretto_toolchains.bzl",
    )
    _HOST_CONFIGS = ("gcc_host", "clang_host", "python_host", "java_host", "go_host")
    _VENDOR_CONFIGS = ("gcc_remote", "clang_remote", "local_corretto", "remote_corretto")

    def test_host_toolchains_gating(self) -> None:
        """host_toolchains ON ships each language's toolchain dir, its host
        registration, and the README section, without the vendor toolchains;
        OFF drops them while keeping every language's hermetic default."""
        langs = {"python", "cpp", "java", "go"}
        on = self._scaffold(langs, features={"host_toolchains"})
        off = self._scaffold(langs)

        for d in ("tools/cpp/toolchains", "tools/go/toolchains", "tools/java/toolchains", "tools/python/toolchains"):
            self.assertTrue((on / d).is_dir(), f"{d} missing with host_toolchains")
            self.assertFalse((off / d).exists(), f"{d} present without host_toolchains")
        self.assertTrue((on / "tools/java/toolchains/host_jdk_discovery.bzl").is_file())
        # The generic remote_cc_toolchain rule ships with the host toolchains.
        self.assertTrue((on / "tools/cpp/toolchains/remote_cc_toolchains.bzl").is_file())
        for rel in self._VENDOR_FILES:
            self.assertFalse((on / rel).exists(), f"{rel} present without vendor_toolchains")

        # cpp_segment: rules_cc dep always; host register block gated; the
        # starter's remote compiler instances need vendor_toolchains.
        cpp_on = (on / "tools" / "cpp" / "cpp_segment.MODULE.bazel").read_text()
        cpp_off = (off / "tools" / "cpp" / "cpp_segment.MODULE.bazel").read_text()
        self.assertIn("rules_cc", cpp_on)
        self.assertIn("rules_cc", cpp_off)
        self.assertIn("host_gcc_cc_toolchain", cpp_on)
        self.assertNotIn("host_gcc_cc_toolchain", cpp_off)
        self.assertNotIn("remote_cc_toolchain", cpp_on)
        self.assertNotIn("remote_cc_toolchain", cpp_off)

        # java_segment: rules_jvm_external always; host JDK gated; no Corretto.
        java_on = (on / "tools" / "java" / "java_segment.MODULE.bazel").read_text()
        java_off = (off / "tools" / "java" / "java_segment.MODULE.bazel").read_text()
        self.assertIn("rules_jvm_external", java_off)
        self.assertIn("local_host_jdk_toolchain", java_on)
        self.assertNotIn("local_host_jdk_toolchain", java_off)
        self.assertNotIn("corretto", java_on)

        # go_segment: local SDK gated.
        self.assertIn("host_go_sdk", (on / "tools" / "go" / "go_segment.MODULE.bazel").read_text())
        self.assertNotIn("host_go_sdk", (off / "tools" / "go" / "go_segment.MODULE.bazel").read_text())

        # .bazelrc: host configs gated; no vendor configs; hermetic default JDK stays.
        rc_on = (on / ".bazelrc").read_text()
        rc_off = (off / ".bazelrc").read_text()
        for cfg in self._HOST_CONFIGS:
            self.assertIn(cfg, rc_on, f"{cfg} missing with host_toolchains")
            self.assertNotIn(cfg, rc_off, f"{cfg} present without host_toolchains")
        for cfg in self._VENDOR_CONFIGS:
            self.assertNotIn(cfg, rc_on, f"{cfg} present without vendor_toolchains")
        self.assertIn("remotejdk_17", rc_on)
        self.assertIn("remotejdk_17", rc_off)

        # READMEs: the section and the toolchain-dir READMEs leave the vendor parts out.
        readme_on = (on / "README.md").read_text()
        self.assertIn("## Other Toolchains", readme_on)
        self.assertNotIn("## Other Toolchains", (off / "README.md").read_text())
        for cfg in self._VENDOR_CONFIGS:
            self.assertNotIn(cfg, readme_on)
        self.assertNotIn("Corretto", (on / "tools/java/toolchains/README.md").read_text())
        cpp_readme = (on / "tools/cpp/toolchains/README.md").read_text()
        self.assertIn("### Add your own compiler", cpp_readme)
        self.assertNotIn("gcc_remote", cpp_readme)
        self._assert_no_markers(on)

    def test_vendor_toolchains_gating(self) -> None:
        """vendor_toolchains adds host_toolchains, the Corretto and remote
        compiler files, configs, segment blocks and README parts."""
        target = self._scaffold({"python", "cpp", "java", "go"}, features={"vendor_toolchains"})
        for rel in self._VENDOR_FILES:
            self.assertTrue((target / rel).is_file(), f"{rel} missing with vendor_toolchains")
        rc = (target / ".bazelrc").read_text()
        for cfg in self._HOST_CONFIGS + self._VENDOR_CONFIGS:
            self.assertIn(cfg, rc, f"{cfg} missing with vendor_toolchains")
        java = (target / "tools" / "java" / "java_segment.MODULE.bazel").read_text()
        for needle in ("local_host_jdk_toolchain", "local_corretto_toolchains", "remote_corretto_toolchains"):
            self.assertIn(needle, java)
        cpp = (target / "tools" / "cpp" / "cpp_segment.MODULE.bazel").read_text()
        for needle in ("host_gcc_cc_toolchain", "remote_xpack_gcc", "remote_llvm_clang"):
            self.assertIn(needle, cpp)
        readme = (target / "README.md").read_text()
        self.assertIn("--config=gcc_remote", readme)
        self.assertIn("--config=java_17_remote_corretto_jdk", readme)
        self.assertIn("## Amazon Corretto JDKs", (target / "tools/java/toolchains/README.md").read_text())
        self.assertIn("remote_xpack_gcc", (target / "tools/cpp/toolchains/README.md").read_text())
        marker = read_bootstrap_marker(target, self.manifest)
        self.assertIsNotNone(marker)
        self.assertEqual(marker[1] if marker else None, {"host_toolchains", "vendor_toolchains"})
        self._assert_no_markers(target)

    def test_vendor_toolchains_rust_link_args_need_cpp_and_rust(self) -> None:
        """The gcc_remote rustc link args ship only with both cpp and rust."""
        with_rust = (self._scaffold({"cpp", "rust"}, features={"vendor_toolchains"}) / ".bazelrc").read_text()
        without = (self._scaffold({"cpp"}, features={"vendor_toolchains"}) / ".bazelrc").read_text()
        self.assertIn("build:gcc_remote --@rules_rust", with_rust)
        self.assertNotIn("build:gcc_remote --@rules_rust", without)

    def test_host_toolchains_noop_for_rust(self) -> None:
        """Selecting host_toolchains with only Rust is a clean no-op: no toolchain
        dirs, no README section (rules_rust has no local toolchain)."""
        target = self._scaffold({"rust"}, features={"host_toolchains"})
        self.assertFalse((target / "tools" / "cpp" / "toolchains").exists())
        self.assertNotIn("## Other Toolchains", (target / "README.md").read_text())

    def test_host_toolchains_noop_for_js(self) -> None:
        """host_toolchains with only js is a clean no-op, as it is for Rust:
        rules_js always supplies Node.js and pnpm."""
        target = self._scaffold({"js"}, features={"host_toolchains"})
        self.assertEqual(list((target / "tools").glob("*/toolchains")), [])
        self.assertNotIn("## Other Toolchains", (target / "README.md").read_text())
        self._assert_no_markers(target)

    def test_module_labels_resolve_with_features(self) -> None:
        """MODULE-file labels resolve under feature selections too.

        The 63 language subsets run featureless, so a file referenced only from
        a ``feature:`` section (the publish and coverage segments) is
        exercised here: every feature at once, each
        feature that gates a MODULE reference alone, and the empty selection.
        """
        selections: list[tuple[set[str], set[str]]] = [
            (set(LANGUAGES), set(self.manifest.features)),
            ({"cpp"}, {"lint"}),
            ({"cpp", "java"}, {"host_toolchains"}),
            ({"cpp", "java"}, {"vendor_toolchains"}),
            ({"java"}, {"lint"}),
            (set(), {"publish"}),
            (set(), {"coverage"}),
            (set(), {"electron"}),
            (set(), set()),
        ]
        for selected, features in selections:
            with self.subTest(languages=sorted(selected), features=sorted(features)):
                languages = effective_languages(self.manifest, selected, features)
                target = self._scaffold(languages, features=features)
                self._assert_no_markers(target)
                self._assert_module_labels_resolve(target)
                self._assert_bazelrc_repos_resolve(target)
                # The lint feature's per-language files: present with one of their
                # languages AND lint, absent otherwise.
                for tag, rels in self.manifest.features["lint"].language_files.items():
                    tags = {t.strip() for t in tag.split(",")}
                    for rel in rels:
                        self.assertEqual((target / rel).is_file(), bool(tags & languages) and "lint" in features, rel)

    def test_inventory_is_every_file_the_scaffold_leaves(self) -> None:
        """The marker's inventory is exactly the files on disk after a fresh
        scaffold, outside the module dir, ``.git`` and the marker itself — so a
        new write that bypasses the inventory fails here."""
        selections: list[tuple[set[str], set[str]]] = [
            (set(LANGUAGES), set(self.manifest.features)),
            ({"python"}, set()),
        ]
        for selected, features in selections:
            with self.subTest(languages=sorted(selected), features=sorted(features)):
                languages = effective_languages(self.manifest, selected, features)
                target = self._scaffold(languages, features=features)
                inventory = read_bootstrap_inventory(target)
                self.assertIsNotNone(inventory)
                on_disk = {
                    path.relative_to(target).as_posix()
                    for path in target.rglob("*")
                    if (path.is_file() or path.is_symlink())
                    and path.relative_to(target).parts[0] not in {".git", TEST_MODULE_DIR}
                }
                on_disk.discard(BOOTSTRAP_MARKER_FILE)
                self.assertEqual(set(inventory or {}), on_disk)
                for rel, fingerprint in (inventory or {}).items():
                    self.assertEqual(fingerprint, file_fingerprint(target / rel), rel)


# ── Dynamic test generation for all 63 non-empty subsets ─────────────


def _make_test(combo: tuple[str, ...]):  # type: ignore[type-arg]
    """Create a test method for the given language combination."""

    def test_method(self: TestScaffolder) -> None:
        self._assert_scaffold_correct(set(combo))

    test_method.__doc__ = f"Scaffold with {{{', '.join(combo)}}}"
    return test_method


for _size in range(1, len(LANGUAGES) + 1):
    for _combo in itertools.combinations(LANGUAGES, _size):
        _name = "test_scaffold_" + "_".join(_combo)
        setattr(TestScaffolder, _name, _make_test(_combo))


if __name__ == "__main__":
    unittest.main()
