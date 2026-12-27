"""Regression tests — manifest and source repository consistency.

These tests verify that the bootstrap manifest stays in sync with the
actual repository files and section markers as the codebase evolves.
They catch:
  - Files referenced in the manifest that no longer exist
  - Composite files with unbalanced or orphaned markers
  - Marker tags that reference unknown languages
  - Key composite files missing expected language sections
  - A shipped test outliving the sections of the module it exercises
"""

import json
import re
import subprocess
import tempfile
import typing
import unittest
from pathlib import Path
from unittest import mock

from bootstrap.manifest import (
    BootstrapManifest,
    effective_excluded_files,
    load_manifest,
    resolve_files,
)
from bootstrap.processor import filter_sections, has_user_region
from bootstrap.scaffolder import (
    _LOCK_REFRESH_COMMANDS,
    _MERGERS,
    _format_cmd,
    module_lock_command,
    refresh_module_lock,
)

# Expected language keys — any change here is intentional.
EXPECTED_LANGUAGES = {"python", "cpp", "rust", "java", "go", "js"}

# Regex patterns matching section markers (mirror processor._BEGIN_RE / _END_RE)
_BEGIN_RE = re.compile(r"^\s*#\s*---\s*BEGIN\s+((?:lang|feature):\S+|exclude)\s*---\s*$", re.MULTILINE)
_END_RE = re.compile(r"^\s*#\s*---\s*END\s+((?:lang|feature):\S+|exclude)\s*---\s*$", re.MULTILINE)

# `exports_files([...])` with a literal list (glob() forms are skipped) and the
# quoted filenames inside it — used to verify exported siblings are shipped.
_EXPORTS_RE = re.compile(r"exports_files\(\s*\[([^\]]*)\]")
_QUOTED_RE = re.compile(r"""["']([^"']+)["']""")

# A quoted workspace label (`"//tools/lint:linters.bzl"`) as a gazelle
# generator writes it into a user BUILD file.
_LABEL_RE = re.compile(r'"(//[A-Za-z0-9_/.+-]*(?::[A-Za-z0-9_.+-]+)?)"')

# Private module-level names a filtered Python source still defines (`def _x`
# or `_X = ...`), and the `engine._x` uses a filtered test makes of them.
_DEFINED_RE = re.compile(r"^(?:def\s+)?(_\w+)", re.MULTILINE)
_USED_RE = re.compile(r"\bengine\.(_\w+)")

# `"kind": "flavor",` in the engine's bench-flavor map, and the `("kind",
# "flavor")` rows the test pins it against.
_FLAVOR_MAP_RE = re.compile(r'^\s*"(\w+)":\s*"(\w+)",\s*$', re.MULTILINE)
_FLAVOR_ROW_RE = re.compile(r'\(\s*"(\w+)",\s*"(\w+)"\s*\)')


def _exported_filenames(content: str) -> list[str]:
    """Package-relative names exported via ``exports_files([...])`` in *content*."""
    names: list[str] = []
    for match in _EXPORTS_RE.finditer(content):
        names.extend(_QUOTED_RE.findall(match.group(1)))
    return names


def _find_source_root() -> Path:
    """Locate the monorepo root by walking up from this test file."""
    return Path(__file__).resolve().parents[3]


class TestManifestFilesExist(unittest.TestCase):
    """Every file and directory referenced in the manifest must exist."""

    source_root: Path
    manifest: BootstrapManifest

    @classmethod
    def setUpClass(cls) -> None:
        cls.source_root = _find_source_root()
        cls.manifest = load_manifest(cls.source_root / "tools" / "bootstrap" / "bootstrap_manifest.toml")

    def test_all_core_files_exist(self) -> None:
        for f in self.manifest.core_files:
            path = self.source_root / f
            self.assertTrue(
                path.exists() or path.is_symlink(),
                f"core file missing: {f}",
            )

    def test_all_language_files_exist(self) -> None:
        for lang, config in self.manifest.languages.items():
            for f in config.files:
                self.assertTrue(
                    (self.source_root / f).exists(),
                    f"language file missing: {f} ({lang})",
                )

    def test_all_core_directories_exist(self) -> None:
        for d in self.manifest.core_directories:
            self.assertTrue(
                (self.source_root / d).is_dir(),
                f"core directory missing: {d}",
            )

    def test_all_language_directories_exist(self) -> None:
        for lang, config in self.manifest.languages.items():
            for d in config.directories:
                self.assertTrue(
                    (self.source_root / d).is_dir(),
                    f"language directory missing: {d} ({lang})",
                )

    def test_all_language_files_entries_exist(self) -> None:
        for tag, files in self.manifest.language_files.items():
            for f in files:
                self.assertTrue(
                    (self.source_root / f).exists(),
                    f"language_files entry missing: {f} (tag={tag})",
                )

    def test_all_feature_entries_exist(self) -> None:
        """Every path a feature ships must exist: a renamed patch that the
        manifest still lists otherwise fails only when a scaffold copies it."""
        for name, feat in self.manifest.features.items():
            for f in feat.files + feat.composite_files:
                self.assertTrue((self.source_root / f).exists(), f"feature file missing: {f} ({name})")
            for d in feat.directories:
                self.assertTrue((self.source_root / d).is_dir(), f"feature directory missing: {d} ({name})")
            for group in (feat.language_files, feat.composite_language_files):
                for tag, files in group.items():
                    for f in files:
                        self.assertTrue(
                            (self.source_root / f).exists(),
                            f"feature language file missing: {f} ({name}, tag={tag})",
                        )

    def test_all_composite_files_exist(self) -> None:
        for f in self.manifest.composite_files:
            self.assertTrue(
                (self.source_root / f).exists(),
                f"composite file missing: {f}",
            )

    def test_all_excluded_files_exist(self) -> None:
        """Excluded files should still exist in the source repo."""
        for f in self.manifest.excluded_files:
            self.assertTrue(
                (self.source_root / f).exists(),
                f"excluded file missing from repo: {f}",
            )


class TestExportedFilesShipped(unittest.TestCase):
    """Files a shipped BUILD exports must themselves be shipped.

    The reverse of :class:`TestManifestFilesExist`: that class checks every
    *listed* path exists; this checks the manifest does not *forget* a file that
    a curated BUILD references. ``tools/lint/BUILD`` exporting
    ``clippy_assert_empty.sh`` without the script being in the manifest is the
    bug this guards — the scaffold built fine until a rust ``.lint`` target tried
    to consume the absent input.
    """

    source_root: Path
    manifest: BootstrapManifest

    @classmethod
    def setUpClass(cls) -> None:
        cls.source_root = _find_source_root()
        cls.manifest = load_manifest(cls.source_root / "tools" / "bootstrap" / "bootstrap_manifest.toml")

    def test_exported_files_are_shipped(self) -> None:
        # The full selection renders every section, so each exports_files block is
        # present and every exported sibling must resolve into the shipped set.
        all_features = set(self.manifest.features)
        resolved = resolve_files(self.manifest, EXPECTED_LANGUAGES, all_features)
        excluded = effective_excluded_files(self.manifest, all_features)
        listed = set(resolved.copy) | set(resolved.composite)
        directories = resolved.directories

        def is_shipped(rel: str) -> bool:
            if rel in listed:
                return True
            # Files under a copied tool directory ride along unless excluded.
            under_dir = any(rel == d or rel.startswith(f"{d}/") for d in directories)
            return under_dir and rel not in excluded

        # Only individually-curated BUILDs can drift: a directory copytree ships
        # its exports alongside it, so the "forgot to list it" gap can't occur.
        build_files = [f for f in (*resolved.composite, *resolved.copy) if Path(f).name in ("BUILD", "BUILD.bazel")]
        for build in build_files:
            content = filter_sections(
                (self.source_root / build).read_text(encoding="utf-8"),
                EXPECTED_LANGUAGES,
                all_features,
                filename=build,
            )
            package = Path(build).parent
            for name in _exported_filenames(content):
                rel = name if package == Path(".") else f"{package.as_posix()}/{name}"
                self.assertTrue(
                    is_shipped(rel),
                    f"{build} exports '{name}' but {rel} is not shipped — add it to the manifest",
                )


class TestMarkerIntegrity(unittest.TestCase):
    """Section markers in composite files must be well-formed."""

    source_root: Path
    manifest: BootstrapManifest

    @classmethod
    def setUpClass(cls) -> None:
        cls.source_root = _find_source_root()
        cls.manifest = load_manifest(cls.source_root / "tools" / "bootstrap" / "bootstrap_manifest.toml")

    def test_composite_files_have_markers(self) -> None:
        """Every composite file earns the classification: it carries either
        lang/feature/exclude sections to filter, or a user-managed region to
        splice across re-bootstrap (or both). A file with neither belongs in
        [core] or a language list as a plain copy.

        Files with sections must have both a BEGIN and an END (balance of tags
        is checked separately in test_markers_balanced). .bazelignore is the
        section-free case: composite only for its user-managed region.
        """
        for f in self.manifest.composite_files:
            content = (self.source_root / f).read_text(encoding="utf-8")
            begins = _BEGIN_RE.findall(content)
            ends = _END_RE.findall(content)
            if begins or ends:
                self.assertTrue(len(begins) > 0, f"{f} has END but no BEGIN markers")
                self.assertTrue(len(ends) > 0, f"{f} has BEGIN but no END markers")
            else:
                self.assertTrue(
                    has_user_region(content),
                    f"{f} is composite but has neither section markers nor a user-managed region",
                )

    def test_markers_balanced(self) -> None:
        """Every BEGIN has a matching END with the same tag."""
        for f in self.manifest.composite_files:
            content = (self.source_root / f).read_text(encoding="utf-8")
            begins = _BEGIN_RE.findall(content)
            ends = _END_RE.findall(content)
            self.assertEqual(
                sorted(begins),
                sorted(ends),
                f"{f} has unbalanced markers: BEGIN={sorted(begins)} END={sorted(ends)}",
            )

    def test_marker_tags_are_known(self) -> None:
        """Every lang:X tag in markers references a known language or 'core'."""
        known = EXPECTED_LANGUAGES | {"core"}
        for f in self.manifest.composite_files:
            content = (self.source_root / f).read_text(encoding="utf-8")
            for tag in _BEGIN_RE.findall(content):
                if tag == "exclude" or tag.startswith("feature:"):
                    continue
                # tag is "lang:python" or "lang:cpp,java"
                langs = tag.removeprefix("lang:").split(",")
                for lang in langs:
                    self.assertIn(
                        lang,
                        known,
                        f"{f} has unknown tag '{lang}' in marker '{tag}'",
                    )


class TestGeneratorLabelsShipped(unittest.TestCase):
    """Workspace labels a gazelle generator emits must resolve in a scaffold.

    The generators write deps into user BUILD files — ``//tools/profile:
    jmh_annprocess`` on every Java bench, ``//tools/profile/criterion_pprof``
    on every Rust one. A label whose package the manifest does not ship gives a
    derived repo BUILD files that reference nothing: green here, red there, and
    only after the user runs the generator.
    """

    source_root: Path
    manifest: BootstrapManifest

    @classmethod
    def setUpClass(cls) -> None:
        cls.source_root = _find_source_root()
        cls.manifest = load_manifest(cls.source_root / "tools" / "bootstrap" / "bootstrap_manifest.toml")

    def test_emitted_labels_resolve_to_shipped_packages(self) -> None:
        all_features = set(self.manifest.features)
        resolved = resolve_files(self.manifest, EXPECTED_LANGUAGES, all_features)
        excluded = effective_excluded_files(self.manifest, all_features)
        listed = set(resolved.copy) | set(resolved.composite)

        def is_shipped(rel: str) -> bool:
            if rel in listed:
                return True
            under_dir = any(rel == d or rel.startswith(f"{d}/") for d in resolved.directories)
            return under_dir and rel not in excluded

        generators = sorted(self.source_root.glob("tools/*/gazelle/*.go"))
        self.assertTrue(generators, "no gazelle generators found")
        for generator in generators:
            rel = generator.relative_to(self.source_root).as_posix()
            content = filter_sections(
                generator.read_text(encoding="utf-8"), EXPECTED_LANGUAGES, all_features, filename=rel
            )
            for label in sorted(set(_LABEL_RE.findall(content))):
                package, _, target = label[2:].partition(":")
                build = next(
                    (b for b in (f"{package}/BUILD", f"{package}/BUILD.bazel") if (self.source_root / b).is_file()),
                    None,
                )
                self.assertIsNotNone(build, f"{rel} emits '{label}' but {package} has no BUILD file")
                assert build is not None  # narrowed for the type checker
                required = [build]
                # A file target (linters.bzl, a .sh helper) must ship itself,
                # not merely its package.
                if "." in target:
                    required.append(f"{package}/{target}")
                for need in required:
                    self.assertTrue(
                        (self.source_root / need).is_file(),
                        f"{rel} emits '{label}' but {need} does not exist",
                    )
                    self.assertTrue(
                        is_shipped(need),
                        f"{rel} emits '{label}' but {need} is not shipped — add it to the manifest",
                    )


class TestProfilingRunnerTestsFilterWithIt(unittest.TestCase):
    """The runner's test must be filtered by the same sections as the runner.

    ``engine.py`` gates its per-language bench helpers behind ``lang:`` markers,
    so a fork without java has no ``_jmh_args``. Shipping the test that pins
    those helpers unfiltered is a green source repo and a red derived one — the
    bug this guards. Only cpp and java vary: the profiling feature requires
    rust, go and python.
    """

    source_root: Path

    @classmethod
    def setUpClass(cls) -> None:
        cls.source_root = _find_source_root()

    ENGINE = "tools/profile/src/profiling/engine.py"
    TEST = "tools/profile/tests/test_engine.py"
    SELECTIONS = [{"rust", "go", "python"} | extra for extra in ({"cpp"}, {"java"}, set(), {"cpp", "java"})]

    def _filtered(self, rel: str, languages: set[str]) -> str:
        content = (self.source_root / rel).read_text(encoding="utf-8")
        return filter_sections(content, languages, {"profiling"}, filename=rel)

    def test_the_test_uses_only_helpers_the_engine_keeps(self) -> None:
        for languages in self.SELECTIONS:
            engine = self._filtered(self.ENGINE, languages)
            test = self._filtered(self.TEST, languages)
            defined = set(_DEFINED_RE.findall(engine))
            for used in sorted(set(_USED_RE.findall(test))):
                self.assertIn(
                    used,
                    defined,
                    f"test_engine.py calls engine.{used}, stripped from engine.py for {sorted(languages)}",
                )

    def test_the_flavor_table_pins_only_kinds_the_engine_maps(self) -> None:
        """The flavor rows name rule kinds rather than symbols, so they survive
        stripping silently — until the assertion runs and the kind is unknown."""
        for languages in self.SELECTIONS:
            flavors = dict(_FLAVOR_MAP_RE.findall(self._filtered(self.ENGINE, languages)))
            rows = _FLAVOR_ROW_RE.findall(self._filtered(self.TEST, languages))
            self.assertTrue(rows, "the flavor table should not filter away entirely")
            for kind, flavor in rows:
                self.assertEqual(
                    flavors.get(kind),
                    flavor,
                    f"test_engine.py expects {kind} -> {flavor}, absent from _BENCH_FLAVORS for {sorted(languages)}",
                )


class TestManifestConsistency(unittest.TestCase):
    """Cross-section consistency checks within the manifest."""

    source_root: Path
    manifest: BootstrapManifest

    @classmethod
    def setUpClass(cls) -> None:
        cls.source_root = _find_source_root()
        cls.manifest = load_manifest(cls.source_root / "tools" / "bootstrap" / "bootstrap_manifest.toml")

    def test_manifest_languages_match_expected(self) -> None:
        """The manifest defines exactly the expected set of languages."""
        self.assertEqual(set(self.manifest.languages.keys()), EXPECTED_LANGUAGES)

    def test_no_duplicate_files_across_sections(self) -> None:
        """No file appears in both core and language-specific sections."""
        core_set = set(self.manifest.core_files)
        for lang, config in self.manifest.languages.items():
            for f in config.files:
                self.assertNotIn(f, core_set, f"{f} is in both core and {lang}")


class TestKeyCompositeFiles(unittest.TestCase):
    """Key composite files contain the expected language sections."""

    source_root: Path

    @classmethod
    def setUpClass(cls) -> None:
        cls.source_root = _find_source_root()

    def _read(self, rel_path: str) -> str:
        return (self.source_root / rel_path).read_text(encoding="utf-8")

    def test_module_bazel_has_all_language_includes(self) -> None:
        content = self._read("MODULE.bazel")
        for lang in EXPECTED_LANGUAGES:
            self.assertRegex(
                content,
                rf"BEGIN\s+lang:\S*{lang}",
                f"MODULE.bazel missing section for {lang}",
            )

    def test_format_build_has_all_language_params(self) -> None:
        content = self._read("tools/format/BUILD")
        expected_params = {
            "python": "format:ruff",
            "cpp": "clang-format",
            "rust": "rustfmt",
            "java": "clang_format_wrapper",
            "go": "gofumpt",
            "js": "prettier",
        }
        self.assertEqual(set(expected_params), EXPECTED_LANGUAGES, "each language needs a formatter")
        for lang, param in expected_params.items():
            self.assertIn(
                param,
                content,
                f"format/BUILD missing {lang} param '{param}'",
            )

    def test_clang_format_has_tagged_languages(self) -> None:
        content = self._read(".clang-format")
        for lang in ("cpp", "java"):
            self.assertRegex(
                content,
                rf"BEGIN\s+lang:{lang}",
                f".clang-format missing section for {lang}",
            )

    def test_gazelle_directives_filter_per_feature(self) -> None:
        """The shared directive vocabulary (shipped under lint OR publish) keeps
        only the selected feature's directives once filtered.

        Both feature blocks are present in the source, and each survives alone
        when only its feature is selected — so a publish-only fork doesn't carry
        lint_* directives (and vice versa), while neither block is empty.
        """
        content = self._read("tools/gazelle/directives/directives.go")
        # Source carries both feature blocks.
        self.assertRegex(content, r"BEGIN\s+feature:lint")
        self.assertRegex(content, r"BEGIN\s+feature:publish")

        lint_only = filter_sections(content, set(), {"lint"}, filename="directives.go")
        self.assertIn("lint_ignore", lint_only)
        self.assertNotIn("publish_ignore", lint_only)
        # The stripped publish block was the tail of the const(...) group; no
        # blank may dangle before its closing paren (gofmt would flag it).
        self.assertNotIn("\n\n)", lint_only)

        publish_only = filter_sections(content, set(), {"publish"}, filename="directives.go")
        self.assertIn("publish_ignore", publish_only)
        self.assertNotIn("lint_ignore", publish_only)
        self.assertNotIn("\n\n)", publish_only)

    def test_kinds_go_keeps_separator_for_surviving_lang(self) -> None:
        """kinds.go's const(...) has `loadLinters` then a blank, then per-lang
        kind constants. Filtering to one language must keep that blank, else
        gofmt re-aligns the `=` columns of the now-merged group (re-bootstrap
        churn). Regression for the over-eager blank stripping.
        """
        content = self._read("tools/lint/gazelle/kinds.go")
        py_only = filter_sections(content, {"python"}, set(), filename="kinds.go")
        self.assertIn("kindRuffTest", py_only)
        self.assertNotIn("kindClangTidyTest", py_only)
        # loadLinters stays separated from the kind group (no gofmt re-align).
        self.assertRegex(py_only, r'loadLinters = "//tools/lint:linters\.bzl"\n\n\s*kindRuffTest')
        # The same for the last group of the block, which is the one of js.
        js_only = filter_sections(content, {"js"}, set(), filename="kinds.go")
        self.assertRegex(js_only, r'loadLinters = "//tools/lint:linters\.bzl"\n\n\s*kindEslintTest = "eslint_test"\n\)')
        self.assertNotIn("kindRuffTest", js_only)

    def test_linters_bzl_has_all_language_linters(self) -> None:
        content = self._read("tools/lint/linters.bzl")
        expected = {
            "python": "ruff",
            "cpp": "clang_tidy",
            "rust": "clippy",
            "java": "pmd",
            "js": "eslint",
        }
        # Go has no entry: nogo runs in the build, not as a lint test.
        self.assertEqual(set(expected), EXPECTED_LANGUAGES - {"go"})
        for lang, linter in expected.items():
            self.assertRegex(
                content,
                rf"BEGIN\s+lang:\S*{lang}",
                f"linters.bzl missing section for {lang}",
            )
            self.assertIn(
                linter,
                content,
                f"linters.bzl missing linter '{linter}' for {lang}",
            )


class TestCliHasNoLanguageListOfItsOwn(unittest.TestCase):
    """The CLI screens must take their languages from the manifest.

    cli.py had a literal list of the first five language keys, so the review
    screen left a sixth language out of its `Languages` line and listed none of
    its files. The CLI needs a terminal and has no test of its own, hence this
    check of its source.
    """

    def test_cli_names_no_language_key(self) -> None:
        source_root = _find_source_root()
        manifest = load_manifest(source_root / "tools" / "bootstrap" / "bootstrap_manifest.toml")
        cli = (source_root / "tools" / "bootstrap" / "src" / "bootstrap" / "cli.py").read_text(encoding="utf-8")
        for key in manifest.languages:
            self.assertNotRegex(cli, rf"""["']{key}["']""", f"cli.py names the language key '{key}'")


class TestLockRefreshMatchesReadme(unittest.TestCase):
    """The lock refresh the CLI runs and the one the README documents are the same."""

    source_root: Path
    manifest: BootstrapManifest

    @classmethod
    def setUpClass(cls) -> None:
        cls.source_root = _find_source_root()
        cls.manifest = load_manifest(cls.source_root / "tools" / "bootstrap" / "bootstrap_manifest.toml")

    def _template(self) -> str:
        return (self.source_root / "tools" / "bootstrap" / "templates" / "README.md").read_text(encoding="utf-8")

    def test_each_refresh_command_is_in_the_section_of_its_language(self) -> None:
        template = self._template()
        for lang, _description, cmd, env_extras in _LOCK_REFRESH_COMMANDS:
            self.assertIn(lang, self.manifest.languages)
            command = _format_cmd([arg.replace("{repo}", self.manifest.original_name) for arg in cmd], env_extras)
            with_lang = filter_sections(template, {lang}, set(), filename="README.md")
            without = filter_sections(template, EXPECTED_LANGUAGES - {lang}, set(), filename="README.md")
            self.assertIn(command, with_lang, f"README template has no lock command for {lang}")
            self.assertNotIn(command, without, f"README lock command for {lang} is not gated by lang:{lang}")

    def test_the_lockfile_sentence_is_gated_by_the_languages_that_have_a_lock(self) -> None:
        sentence = "refresh its lockfile too"
        with_lock = {lang for lang, *_ in _LOCK_REFRESH_COMMANDS}
        template = self._template()
        for lang in EXPECTED_LANGUAGES:
            rendered = filter_sections(template, {lang}, set(), filename="README.md")
            self.assertEqual(sentence in rendered, lang in with_lock, f"lockfile sentence for {lang}")

    def test_each_seed_lock_has_a_refresh_command(self) -> None:
        """A seed is a lock that the repo owns, so the tool must be able to refresh it."""
        with_lock = {lang for lang, *_ in _LOCK_REFRESH_COMMANDS}
        for rel in self.manifest.seed_files:
            owners = {
                lang
                for lang, config in self.manifest.languages.items()
                if rel in config.files or any(rel.startswith(f"{d}/") for d in config.directories)
            }
            self.assertTrue(owners, f"seed {rel} belongs to no language")
            self.assertTrue(owners <= with_lock, f"seed {rel} of {sorted(owners)} has no lock refresh command")

    def test_the_module_lock_command_is_the_last_one_in_every_readme(self) -> None:
        """Every repo has a MODULE.bazel.lock, and each command before this one can move it."""
        template = self._template()
        selections: list[set[str]] = [set(), set(EXPECTED_LANGUAGES), *({lang} for lang in sorted(EXPECTED_LANGUAGES))]
        for selection in selections:
            rendered = filter_sections(template, selection, set(), filename="README.md")
            self.assertIn(module_lock_command(), rendered, f"README of {sorted(selection)} has no module lock command")
            last = rendered.index(module_lock_command())
            self.assertLess(rendered.index("bazel mod tidy"), last)
            for lang, _description, cmd, env_extras in _LOCK_REFRESH_COMMANDS:
                if lang in selection:
                    args = [arg.replace("{repo}", self.manifest.original_name) for arg in cmd]
                    command = _format_cmd(args, env_extras)
                    self.assertLess(rendered.index(command), last, f"the {lang} command comes after the module lock")


class TestModuleLockIsRefreshedLast(unittest.TestCase):
    """MODULE.bazel.lock is refreshed as a whole, after every other step that runs Bazel.

    A Bazel command writes the lock only for the module extensions it evaluates.
    A re-bootstrap that moved rules_rust and Bazel left two entries stale that
    no lock refresh command, finalizer or formatter evaluates, and the repo then
    failed `bazel mod deps --lockfile_mode=error`.
    """

    UPDATE: typing.ClassVar[list[str]] = ["bazel", "mod", "deps", "--lockfile_mode=update"]
    CHECK: typing.ClassVar[list[str]] = ["bazel", "mod", "deps", "--lockfile_mode=error"]

    def test_the_command_evaluates_every_extension(self) -> None:
        self.assertEqual(module_lock_command(), "bazel mod deps --lockfile_mode=update")

    def _refresh(self, *exit_codes: int) -> tuple[bool, list[list[str]]]:
        """Run the refresh with Bazel answering *exit_codes* in turn; return the result and the commands."""
        answers = [subprocess.CompletedProcess([], code) for code in exit_codes]
        with tempfile.TemporaryDirectory() as tmp, mock.patch("bootstrap.scaffolder.subprocess.run") as run:
            run.side_effect = answers
            result = refresh_module_lock(target_path=Path(tmp))
            for call in run.call_args_list:
                self.assertEqual(call.kwargs["cwd"], Path(tmp))
            return result, [call.args[0] for call in run.call_args_list]

    def test_it_refreshes_and_then_runs_the_check(self) -> None:
        result, commands = self._refresh(0, 0)
        self.assertTrue(result)
        self.assertEqual(commands, [self.UPDATE, self.CHECK])

    def test_it_refreshes_again_when_the_refresh_moved_an_input(self) -> None:
        """crate_universe rewrites Cargo.lock after Bazel recorded it, so the first lock is stale."""
        result, commands = self._refresh(0, 2, 0, 0)
        self.assertTrue(result)
        self.assertEqual(commands, [self.UPDATE, self.CHECK, self.UPDATE, self.CHECK])

    def test_it_gives_up_after_three_passes(self) -> None:
        result, commands = self._refresh(0, 2, 0, 2, 0, 2)
        self.assertFalse(result)
        self.assertEqual(commands, [self.UPDATE, self.CHECK] * 3)

    def test_a_failed_refresh_is_not_checked(self) -> None:
        result, commands = self._refresh(1)
        self.assertFalse(result)
        self.assertEqual(commands, [self.UPDATE])

    def test_the_cli_runs_it_after_every_other_bazel_step(self) -> None:
        cli = (_find_source_root() / "tools" / "bootstrap" / "src" / "bootstrap" / "cli.py").read_text(encoding="utf-8")
        calls = [
            "refresh_lock_files(",
            "run_feature_finalizers(",
            "run_formatters(",
            "refresh_module_lock(",
            "write_bootstrap_marker(",
        ]
        order = [cli.index(call) for call in calls]
        self.assertEqual(order, sorted(order), f"cli.py does not call these in this order: {calls}")


class TestNpmStarterPackages(unittest.TestCase):
    """The table of the starter's own npm packages matches the files."""

    source_root: Path
    manifest: BootstrapManifest

    @classmethod
    def setUpClass(cls) -> None:
        cls.source_root = _find_source_root()
        cls.manifest = load_manifest(cls.source_root / "tools" / "bootstrap" / "bootstrap_manifest.toml")

    def test_each_listed_package_is_in_the_starters_file(self) -> None:
        for rel, names in self.manifest.npm_starter_packages.items():
            data = json.loads((self.source_root / rel).read_text(encoding="utf-8"))
            have = {name for section in ("dependencies", "devDependencies") for name in data.get(section, {})}
            self.assertTrue(set(names) <= have, f"{rel} lacks {sorted(set(names) - have)}")

    def test_each_file_with_a_list_is_merged_on_a_rebootstrap(self) -> None:
        """A scaffold gets such a file without some packages, so a plain copy
        on a re-bootstrap would remove the packages of the repo."""
        for rel in self.manifest.npm_starter_packages:
            self.assertIn(rel, _MERGERS, f"{rel} has a package list but no merger")

    def test_each_package_json_that_ships_alone_is_merged(self) -> None:
        resolved = resolve_files(self.manifest, EXPECTED_LANGUAGES, set(self.manifest.features))
        for rel in resolved.copy:
            if Path(rel).name == "package.json":
                self.assertIn(rel, _MERGERS, f"{rel} would be replaced on a re-bootstrap")


class TestReadmeTemplate(unittest.TestCase):
    """The generated-README template exists and has well-formed markers."""

    source_root: Path

    @classmethod
    def setUpClass(cls) -> None:
        cls.source_root = _find_source_root()

    def _template_path(self) -> Path:
        return self.source_root / "tools" / "bootstrap" / "templates" / "README.md"

    def test_template_exists(self) -> None:
        self.assertTrue(self._template_path().is_file(), "README template missing")

    def test_template_lang_feature_markers_balanced(self) -> None:
        """Every #-style lang/feature BEGIN has a matching END (HTML user-managed
        markers are matched separately and are exempt from this check)."""
        content = self._template_path().read_text(encoding="utf-8")
        begins = _BEGIN_RE.findall(content)
        ends = _END_RE.findall(content)
        self.assertEqual(sorted(begins), sorted(ends), "README template has unbalanced lang/feature markers")

    def test_template_renders_clean_across_selections(self) -> None:
        """filter_sections accepts the template for the extreme selections (no
        nested/mismatched markers) and never leaves a lang/feature marker behind,
        while the user-managed region always survives."""
        content = self._template_path().read_text(encoding="utf-8")
        manifest = load_manifest(self.source_root / "tools" / "bootstrap" / "bootstrap_manifest.toml")
        all_langs = EXPECTED_LANGUAGES
        all_feats = set(manifest.features)
        selections = [(set(), set()), (all_langs, all_feats), ({"cpp"}, set()), ({"js"}, {"electron"})]
        for langs, feats in selections:
            rendered = filter_sections(content, langs, feats, filename="README.md")
            self.assertNotRegex(
                rendered,
                r"#\s*---\s*(BEGIN|END)\s+(lang|feature):",
                f"leftover marker for langs={langs} feats={feats}",
            )
            self.assertTrue(has_user_region(rendered), f"user region lost for langs={langs} feats={feats}")

    def test_template_sections_follow_the_selection(self) -> None:
        """The js and electron sections show only for their owner."""
        content = self._template_path().read_text(encoding="utf-8")
        cases = [
            (set(), set(), False, False),
            ({"js"}, set(), True, False),
            ({"js"}, {"electron"}, True, True),
            (EXPECTED_LANGUAGES - {"js"}, set(), False, False),
        ]
        for langs, feats, js, electron in cases:
            rendered = filter_sections(content, langs, feats, filename="README.md")
            self.assertEqual("## JavaScript and TypeScript" in rendered, js, f"js section for {langs} {feats}")
            self.assertEqual("### Electron" in rendered, electron, f"electron section for {langs} {feats}")

    def test_template_eslint_text_needs_lint_and_js(self) -> None:
        content = self._template_path().read_text(encoding="utf-8")
        cases = [({"js", "go"}, {"lint"}, True), ({"js"}, set(), False), ({"go"}, {"lint"}, False)]
        for langs, feats, expected in cases:
            rendered = filter_sections(content, langs, feats, filename="README.md")
            self.assertEqual("eslint.config.mjs" in rendered, expected, f"ESLint text for {langs} {feats}")


class TestRenovateFindsTheLlvmRelease(unittest.TestCase):
    """The regex manager in renovate.json finds the LLVM release in the file it names.

    Nothing else fails when a rewrite of the segment stops the match: Renovate
    then proposes no LLVM update, and reports nothing.
    """

    def test_one_match_string_finds_the_default_release(self) -> None:
        root = _find_source_root()
        segment = "tools/cpp/llvm_segment.MODULE.bazel"
        config = json.loads((root / "renovate.json").read_text(encoding="utf-8"))
        managers = [m for m in config["customManagers"] if m["depNameTemplate"] == "llvm/llvm-project"]
        self.assertEqual(len(managers), 1)
        (manager,) = managers

        (file_pattern,) = manager["managerFilePatterns"]
        self.assertRegex(segment, file_pattern.strip("/"))

        # Renovate names a group (?<name>...), and Python (?P<name>...).
        patterns = [pattern.replace("(?<", "(?P<") for pattern in manager["matchStrings"]]
        text = (root / segment).read_text(encoding="utf-8")
        found = [match["currentValue"] for pattern in patterns for match in re.finditer(pattern, text)]
        self.assertEqual(len(found), 1, f"{segment}: the match strings found {found}")
        # The default entry, not the one of a platform that is held back.
        self.assertRegex(text, rf'llvm_versions? = (\{{\s*"": )?"{re.escape(found[0])}"')


if __name__ == "__main__":
    unittest.main()
