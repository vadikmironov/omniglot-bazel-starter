"""Tests for mint.engine module.

Uses real temporary git repos for build_plan and release tests.
"""

import io
import subprocess
import tempfile
import unittest
from contextlib import redirect_stdout
from pathlib import Path
from unittest.mock import patch

from mint.config import ComponentSetConfig, PublishConfig, SchemaConfig
from mint.engine import (
    INCLUDE_ALL,
    INCLUDE_ARTIFACTS,
    INCLUDE_IMAGES,
    GroupPlan,
    PublishPlan,
    _run_publish,
    build_plan,
    execute_plan,
    print_plan,
)
from mint.git import create_tag

SEMVER = SchemaConfig(
    release="{major}.{minor}.{patch}",
    development="{next_version}.dev{git_count}+{git_commit}",
    auto_increment="patch",
)


def _make_config(
    component_sets: dict | None = None,
    independent: list | None = None,
    schema: str = "{s}",
) -> PublishConfig:
    sets = {}
    if component_sets:
        for name, modules in component_sets.items():
            sets[name] = ComponentSetConfig(modules=modules)
    return PublishConfig(
        schema=schema,
        schemas={"s": SEMVER},
        component_sets=sets,
        independent=independent or [],
    )


def _init_repo(path: Path) -> None:
    """Initialise a git repo with one commit."""
    subprocess.run(["git", "init", "-b", "main"], cwd=path, capture_output=True, check=True)
    subprocess.run(
        ["git", "config", "user.email", "test@test.com"],
        cwd=path,
        capture_output=True,
        check=True,
    )
    subprocess.run(
        ["git", "config", "user.name", "Test"],
        cwd=path,
        capture_output=True,
        check=True,
    )
    (path / "README").write_text("init")
    subprocess.run(["git", "add", "."], cwd=path, capture_output=True, check=True)
    subprocess.run(
        ["git", "commit", "-m", "initial"],
        cwd=path,
        capture_output=True,
        check=True,
    )


def _commit(path: Path, msg: str = "change") -> None:
    (path / msg.replace(" ", "_")).write_text(msg)
    subprocess.run(["git", "add", "."], cwd=path, capture_output=True, check=True)
    subprocess.run(
        ["git", "commit", "-m", msg],
        cwd=path,
        capture_output=True,
        check=True,
    )


# ── build_plan: dev mode ────────────────────────────────────────────


class TestBuildPlanDev(unittest.TestCase):
    def setUp(self):
        self.tmpdir = tempfile.mkdtemp()
        self.repo = Path(self.tmpdir)
        _init_repo(self.repo)

    def test_no_tags(self):
        config = _make_config()
        plan = build_plan(config, mode="dev", scope="//modules/foo", cwd=self.repo)
        self.assertEqual(plan.mode, "dev")
        self.assertEqual(len(plan.groups), 1)
        g = plan.groups[0]
        # No prior tag → next is 0.0.1, dev version includes .dev and +
        self.assertIn(".dev", g.raw_version)
        self.assertIn("+", g.raw_version)
        self.assertIsNone(g.tag)

    def test_with_existing_tag(self):
        create_tag("v1.2.3", cwd=self.repo)
        _commit(self.repo, "after-tag")
        config = _make_config()
        plan = build_plan(config, mode="dev", scope="//modules/foo", cwd=self.repo)
        g = plan.groups[0]
        self.assertTrue(g.raw_version.startswith("1.2.4.dev1+"))

    def test_component_set_scope(self):
        config = _make_config(
            component_sets={"backend": ["//modules/a", "//modules/b"]},
        )
        plan = build_plan(config, mode="dev", scope="backend", cwd=self.repo)
        self.assertEqual(len(plan.groups), 1)
        self.assertEqual(plan.groups[0].tag_prefix, "backend/")
        self.assertEqual(plan.groups[0].modules, ["//modules/a", "//modules/b"])

    def test_version_override(self):
        config = _make_config()
        plan = build_plan(
            config,
            mode="dev",
            scope="//modules/foo",
            version_override="1.0.0-custom",
            cwd=self.repo,
        )
        g = plan.groups[0]
        self.assertEqual(g.raw_version, "1.0.0-custom")
        self.assertIsNone(g.tag)


# ── build_plan: release mode ────────────────────────────────────────


class TestBuildPlanRelease(unittest.TestCase):
    def setUp(self):
        self.tmpdir = tempfile.mkdtemp()
        self.repo = Path(self.tmpdir)
        _init_repo(self.repo)

    def _git(self, *args: str) -> None:
        subprocess.run(["git", *args], cwd=self.repo, capture_output=True, check=True)

    def test_version_comes_from_the_released_branch(self):
        # origin/1.x is at 1.0.0 plus one commit. The checkout is ahead of it.
        create_tag("v1.0.0", cwd=self.repo)
        _commit(self.repo, "fix")
        self._git("update-ref", "refs/remotes/origin/1.x", "HEAD")
        _commit(self.repo, "feature")
        create_tag("v2.0.0", cwd=self.repo)
        config = _make_config()
        plan = build_plan(config, mode="release", scope="//modules/foo", branch="1.x", cwd=self.repo)
        self.assertEqual(plan.groups[0].tag, "v1.0.1")
        plan = build_plan(config, mode="dev", scope="//modules/foo", cwd=self.repo)
        self.assertTrue(plan.groups[0].raw_version.startswith("2.0.1.dev0+"))

    def test_commit_count_comes_from_the_released_branch(self):
        self._git("update-ref", "refs/remotes/origin/1.x", "HEAD")
        _commit(self.repo, "feature")
        schema = SchemaConfig(release="{YYYY}.{git_count}", development="", auto_increment=None)
        config = PublishConfig(schema="{s}", schemas={"s": schema}, component_sets={}, independent=[])
        plan = build_plan(config, mode="release", scope="//modules/foo", branch="1.x", cwd=self.repo)
        self.assertTrue(plan.groups[0].raw_version.endswith(".1"), plan.groups[0].raw_version)

    def test_unknown_branch(self):
        with self.assertRaisesRegex(ValueError, "Branch 'nope' not found"):
            build_plan(_make_config(), mode="release", scope="//modules/foo", branch="nope", cwd=self.repo)

    def test_no_tags(self):
        config = _make_config()
        plan = build_plan(config, mode="release", scope="//modules/foo", cwd=self.repo)
        g = plan.groups[0]
        self.assertEqual(g.raw_version, "0.0.1")
        self.assertEqual(g.tag, "v0.0.1")

    def test_increment_from_tag(self):
        create_tag("v1.2.3", cwd=self.repo)
        _commit(self.repo, "bump")
        config = _make_config()
        plan = build_plan(config, mode="release", scope="//modules/foo", cwd=self.repo)
        g = plan.groups[0]
        self.assertEqual(g.raw_version, "1.2.4")
        self.assertEqual(g.tag, "v1.2.4")

    def test_version_override(self):
        config = _make_config()
        plan = build_plan(
            config,
            mode="release",
            scope="//modules/foo",
            version_override="9.9.9",
            cwd=self.repo,
        )
        g = plan.groups[0]
        self.assertEqual(g.raw_version, "9.9.9")
        self.assertEqual(g.tag, "v9.9.9")

    def test_prefixed_tag_for_set(self):
        config = _make_config(
            component_sets={"java_all": ["//modules/j1"]},
        )
        plan = build_plan(config, mode="release", scope="java_all", cwd=self.repo)
        g = plan.groups[0]
        self.assertEqual(g.tag, "java_all/v0.0.1")

    def test_prefixed_tag_increment(self):
        create_tag("java_all/v2.0.0", cwd=self.repo)
        _commit(self.repo, "bump")
        config = _make_config(
            component_sets={"java_all": ["//modules/j1"]},
        )
        plan = build_plan(config, mode="release", scope="java_all", cwd=self.repo)
        g = plan.groups[0]
        self.assertEqual(g.raw_version, "2.0.1")
        self.assertEqual(g.tag, "java_all/v2.0.1")


# ── build_plan: edge cases ──────────────────────────────────────────


class TestBuildPlanEdge(unittest.TestCase):
    def setUp(self):
        self.tmpdir = tempfile.mkdtemp()
        self.repo = Path(self.tmpdir)
        _init_repo(self.repo)

    def test_no_scope(self):
        """Without a scope, the plan has the modules of the config and the others with a :publish target."""
        config = _make_config(component_sets={"tools": ["//modules/a", "//modules/b"]})
        with patch("mint.engine._find_publish_modules", return_value=["//modules/b", "//modules/c"]):
            plan = build_plan(config, mode="release", cwd=self.repo)
        modules = {g.tag: g.modules for g in plan.groups}
        self.assertEqual(modules, {"v0.0.1": ["//modules/c"], "tools/v0.0.1": ["//modules/a", "//modules/b"]})

    def test_formatted_version_with_prefix(self):
        config = _make_config(schema="prefix_{s}")
        plan = build_plan(
            config,
            mode="release",
            scope="//modules/foo",
            version_override="1.0.0",
            cwd=self.repo,
        )
        g = plan.groups[0]
        self.assertEqual(g.raw_version, "1.0.0")
        self.assertEqual(g.formatted_version, "prefix_1.0.0")

    def test_branch_stored_in_plan(self):
        subprocess.run(["git", "update-ref", "refs/remotes/origin/main", "HEAD"], cwd=self.repo, check=True)
        config = _make_config()
        plan = build_plan(
            config,
            mode="release",
            scope="//modules/foo",
            branch="main",
            version_override="1.0.0",
            cwd=self.repo,
        )
        self.assertEqual(plan.branch, "main")


# ── execute_plan ─────────────────────────────────────────────────────


class TestExecutePlan(unittest.TestCase):
    def test_empty_plan(self):
        plan = PublishPlan(mode="dev", branch=None, groups=[])
        buf = io.StringIO()
        with redirect_stdout(buf):
            execute_plan(plan, include=INCLUDE_ALL)
        self.assertIn("Nothing to publish", buf.getvalue())

    def test_rejects_unknown_include_value(self):
        plan = PublishPlan(mode="dev", branch=None, groups=[])
        with self.assertRaises(ValueError):
            execute_plan(plan, include="bogus")

    @patch("mint.engine._bazel_target_exists", return_value=False)
    def test_dry_run_prints_plan(self, _mock_exists):
        plan = PublishPlan(
            mode="release",
            branch="main",
            groups=[
                GroupPlan(
                    tag_prefix="",
                    modules=["//modules/foo"],
                    raw_version="1.0.0",
                    formatted_version="1.0.0",
                    tag="v1.0.0",
                ),
            ],
        )
        buf = io.StringIO()
        with redirect_stdout(buf):
            execute_plan(plan, include=INCLUDE_ALL, dry_run=True)
        output = buf.getvalue()
        self.assertIn("release", output)
        self.assertIn("1.0.0", output)
        self.assertIn("v1.0.0", output)
        self.assertIn("//modules/foo:publish", output)

    @patch("mint.engine._bazel_target_exists", return_value=False)
    @patch("mint.engine._run_publish")
    def test_dev_calls_run_publish(self, mock_run, _mock_exists):
        plan = PublishPlan(
            mode="dev",
            branch=None,
            groups=[
                GroupPlan(
                    tag_prefix="",
                    modules=["//modules/a", "//modules/b"],
                    raw_version="1.0.0.dev1+abc",
                    formatted_version="1.0.0.dev1+abc",
                    tag=None,
                ),
            ],
        )
        buf = io.StringIO()
        with redirect_stdout(buf):
            execute_plan(plan, include=INCLUDE_ALL, cwd=Path(tempfile.gettempdir()))
        self.assertEqual(mock_run.call_count, 2)
        mock_run.assert_any_call("//modules/a:publish", "1.0.0.dev1+abc", "dev", None, cwd=Path(tempfile.gettempdir()))
        mock_run.assert_any_call("//modules/b:publish", "1.0.0.dev1+abc", "dev", None, cwd=Path(tempfile.gettempdir()))

    def test_build_gets_the_version(self):
        with patch("mint.engine.subprocess.run") as mock_run, redirect_stdout(io.StringIO()):
            _run_publish("//modules/a:publish", "1.2.3", "release", "v1.2.3")
        self.assertEqual(
            mock_run.call_args.args[0],
            ["bazel", "run", "--config=publish", "--stamp", "--embed_label=1.2.3", "//modules/a:publish"],
        )
        self.assertEqual(mock_run.call_args.kwargs["env"]["PUBLISH_VERSION"], "1.2.3")
        self.assertEqual(mock_run.call_args.kwargs["env"]["PUBLISH_TAG"], "v1.2.3")

    def test_skips_a_target_that_this_system_cannot_build(self):
        for answer, commands in (("True\n", ["cquery"]), ("False\n", ["cquery", "run"])):
            with (
                self.subTest(answer),
                patch("mint.engine.sys.platform", "linux"),
                patch("mint.engine.subprocess.run") as mock_run,
                redirect_stdout(io.StringIO()),
            ):
                mock_run.return_value.stdout = answer
                _run_publish("//modules/a:publish", "1.2.3", "release", "v1.2.3")
                self.assertEqual([call.args[0][1] for call in mock_run.call_args_list], commands)

    def test_windows_runs_a_garbage_collection_before_each_build(self):
        for platform, commands in (("win32", ["info", "run"]), ("linux", ["run"]), ("darwin", ["run"])):
            with (
                self.subTest(platform),
                patch("mint.engine.sys.platform", platform),
                patch("mint.engine._is_incompatible", return_value=False),
                patch("mint.engine.subprocess.run") as mock_run,
                redirect_stdout(io.StringIO()),
            ):
                _run_publish("//modules/a:publish", "1.2.3", "release", "v1.2.3")
                self.assertEqual([call.args[0][1] for call in mock_run.call_args_list], commands)

    @patch("mint.engine._bazel_target_exists", return_value=True)
    @patch("mint.engine._run_publish")
    def test_dev_runs_artifact_then_image_when_both_exist(self, mock_run, _mock_exists):
        plan = PublishPlan(
            mode="dev",
            branch=None,
            groups=[
                GroupPlan(
                    tag_prefix="",
                    modules=["//modules/java_app"],
                    raw_version="1.0.0",
                    formatted_version="1.0.0",
                    tag=None,
                ),
            ],
        )
        with redirect_stdout(io.StringIO()):
            execute_plan(plan, include=INCLUDE_ALL)
        self.assertEqual(mock_run.call_count, 2)
        # Order matters: artifact first, image second.
        call_targets = [c.args[0] for c in mock_run.call_args_list]
        self.assertEqual(
            call_targets,
            ["//modules/java_app:publish", "//modules/java_app:publish_image"],
        )

    @patch("mint.engine._bazel_target_exists", return_value=False)
    @patch("mint.engine._run_publish")
    def test_dev_skips_image_when_target_absent(self, mock_run, _mock_exists):
        plan = PublishPlan(
            mode="dev",
            branch=None,
            groups=[
                GroupPlan(
                    tag_prefix="",
                    modules=["//modules/java_lib"],
                    raw_version="1.0.0",
                    formatted_version="1.0.0",
                    tag=None,
                ),
            ],
        )
        with redirect_stdout(io.StringIO()):
            execute_plan(plan, include=INCLUDE_ALL)
        self.assertEqual(mock_run.call_count, 1)
        mock_run.assert_called_with("//modules/java_lib:publish", "1.0.0", "dev", None, cwd=None)

    @patch("mint.engine._bazel_target_exists", return_value=True)
    @patch("mint.engine._run_publish")
    def test_include_artifacts_suppresses_image_track(self, mock_run, _mock_exists):
        plan = PublishPlan(
            mode="dev",
            branch=None,
            groups=[
                GroupPlan(
                    tag_prefix="",
                    modules=["//modules/java_app"],
                    raw_version="1.0.0",
                    formatted_version="1.0.0",
                    tag=None,
                ),
            ],
        )
        with redirect_stdout(io.StringIO()):
            execute_plan(plan, include=INCLUDE_ARTIFACTS)
        self.assertEqual(mock_run.call_count, 1)
        mock_run.assert_called_with("//modules/java_app:publish", "1.0.0", "dev", None, cwd=None)

    @patch("mint.engine._bazel_target_exists", return_value=True)
    @patch("mint.engine._run_publish")
    def test_include_images_suppresses_artifact_track(self, mock_run, _mock_exists):
        plan = PublishPlan(
            mode="dev",
            branch=None,
            groups=[
                GroupPlan(
                    tag_prefix="",
                    modules=["//modules/java_app"],
                    raw_version="1.0.0",
                    formatted_version="1.0.0",
                    tag=None,
                ),
            ],
        )
        with redirect_stdout(io.StringIO()):
            execute_plan(plan, include=INCLUDE_IMAGES)
        self.assertEqual(mock_run.call_count, 1)
        mock_run.assert_called_with("//modules/java_app:publish_image", "1.0.0", "dev", None, cwd=None)


# ── execute_plan: release mode ───────────────────────────────────────


class TestExecuteRelease(unittest.TestCase):
    def setUp(self):
        tmpdir = Path(tempfile.mkdtemp())
        self.remote = tmpdir / "remote.git"
        self.repo = tmpdir / "repo"
        self.repo.mkdir()
        _init_repo(self.repo)
        subprocess.run(["git", "init", "--bare", "-b", "main", str(self.remote)], capture_output=True, check=True)
        subprocess.run(["git", "remote", "add", "origin", str(self.remote)], cwd=self.repo, check=True)
        self._push()

    def _push(self) -> None:
        subprocess.run(["git", "push", "origin", "main"], cwd=self.repo, capture_output=True, check=True)

    def _add_workspace(self, subdir: str) -> Path:
        """Commit a Bazel workspace whose MODULE.bazel names its directory."""
        workspace = self.repo / subdir
        workspace.mkdir(parents=True, exist_ok=True)
        (workspace / "MODULE.bazel").write_text(subdir)
        _commit(self.repo, f"add-{subdir.replace('/', '-')}")
        return workspace

    def _release(self, workspace: Path) -> list[tuple[str, str]]:
        """Release //modules/a; return each target run and the workspace it ran in."""
        plan = PublishPlan(
            mode="release",
            branch="main",
            groups=[
                GroupPlan(
                    tag_prefix="",
                    modules=["//modules/a"],
                    raw_version="1.0.0",
                    formatted_version="1.0.0",
                    tag="v1.0.0",
                ),
            ],
        )
        runs = []

        def record(target: str, _version: str, _mode: str, tag: str | None, cwd: Path) -> None:
            self.assertEqual(tag, "v1.0.0")
            runs.append((target, (cwd / "MODULE.bazel").read_text()))

        with (
            patch("mint.engine._bazel_target_exists", side_effect=lambda _, cwd: (cwd / "MODULE.bazel").is_file()),
            patch("mint.engine._run_publish", side_effect=record),
            redirect_stdout(io.StringIO()),
        ):
            execute_plan(plan, include=INCLUDE_ALL, cwd=workspace)
        return runs

    def _tags(self, repo: Path) -> list[str]:
        result = subprocess.run(["git", "tag"], cwd=repo, capture_output=True, text=True, check=True)
        return result.stdout.split()

    def test_workspace_at_top_level(self):
        workspace = self._add_workspace(".")
        self._push()
        runs = self._release(workspace)
        self.assertEqual(runs, [("//modules/a:publish", "."), ("//modules/a:publish_image", ".")])
        self.assertEqual(self._tags(self.remote), ["v1.0.0"])

    def test_workspace_in_subdirectory(self):
        # The outer repository is a Bazel workspace too, and must not be used.
        self._add_workspace(".")
        workspace = self._add_workspace("services/api")
        self._push()
        # The release must not see changes that are only in the working tree.
        (workspace / "MODULE.bazel").write_text("not committed")
        runs = self._release(workspace)
        self.assertEqual(
            runs,
            [("//modules/a:publish", "services/api"), ("//modules/a:publish_image", "services/api")],
        )
        self.assertEqual(self._tags(self.remote), ["v1.0.0"])

    def test_workspace_reached_through_symlink(self):
        workspace = self._add_workspace("services/api")
        self._push()
        link = self.repo.parent / "link"
        link.symlink_to(workspace)
        runs = self._release(link)
        self.assertEqual([where for _, where in runs], ["services/api", "services/api"])

    def test_workspace_missing_on_branch(self):
        self._add_workspace(".")
        # The branch has the directory, but no workspace in it.
        (self.repo / "services/api").mkdir(parents=True)
        (self.repo / "services/api/notes.txt").write_text("notes")
        _commit(self.repo, "add-notes")
        self._push()
        workspace = self._add_workspace("services/api")
        with (
            patch("mint.engine.create_tag") as mock_create_tag,
            self.assertRaisesRegex(ValueError, "'services/api/MODULE.bazel' not found on branch 'main'"),
        ):
            self._release(workspace)
        mock_create_tag.assert_not_called()
        self.assertEqual(self._tags(self.remote), [])


class TestPrintPlan(unittest.TestCase):
    @patch("mint.engine._bazel_target_exists", return_value=False)
    def test_dev_plan_output(self, _mock_exists):
        plan = PublishPlan(
            mode="dev",
            branch=None,
            groups=[
                GroupPlan(
                    tag_prefix="backend/",
                    modules=["//modules/a"],
                    raw_version="1.0.0.dev5+abc",
                    formatted_version="1.0.0.dev5+abc",
                    tag=None,
                ),
            ],
        )
        buf = io.StringIO()
        with redirect_stdout(buf):
            print_plan(plan)
        output = buf.getvalue()
        self.assertIn("dev", output)
        self.assertIn("backend/", output)
        self.assertIn("//modules/a:publish", output)

    @patch("mint.engine._bazel_target_exists", return_value=False)
    def test_release_plan_with_tag(self, _mock_exists):
        plan = PublishPlan(
            mode="release",
            branch="main",
            groups=[
                GroupPlan(
                    tag_prefix="",
                    modules=["//modules/x"],
                    raw_version="2.0.0",
                    formatted_version="2.0.0",
                    tag="v2.0.0",
                ),
            ],
        )
        buf = io.StringIO()
        with redirect_stdout(buf):
            print_plan(plan)
        output = buf.getvalue()
        self.assertIn("Branch: main", output)
        self.assertIn("tag: v2.0.0", output)

    @patch("mint.engine._bazel_target_exists", return_value=True)
    def test_print_plan_shows_image_target_when_present(self, _mock_exists):
        plan = PublishPlan(
            mode="dev",
            branch=None,
            groups=[
                GroupPlan(
                    tag_prefix="",
                    modules=["//modules/java_app"],
                    raw_version="1.0.0",
                    formatted_version="1.0.0",
                    tag=None,
                ),
            ],
        )
        buf = io.StringIO()
        with redirect_stdout(buf):
            print_plan(plan)
        output = buf.getvalue()
        self.assertIn("//modules/java_app:publish", output)
        self.assertIn("//modules/java_app:publish_image", output)

    @patch("mint.engine._bazel_target_exists", return_value=True)
    def test_print_plan_annotates_deselected_image_track(self, _mock_exists):
        plan = PublishPlan(
            mode="dev",
            branch=None,
            groups=[
                GroupPlan(
                    tag_prefix="",
                    modules=["//modules/java_app"],
                    raw_version="1.0.0",
                    formatted_version="1.0.0",
                    tag=None,
                ),
            ],
        )
        buf = io.StringIO()
        with redirect_stdout(buf):
            print_plan(plan, include=INCLUDE_ARTIFACTS)
        output = buf.getvalue()
        self.assertIn(
            "//modules/java_app:publish_image (skipped: --include-pub-targets=artifacts)",
            output,
        )

    @patch("mint.engine._bazel_target_exists", return_value=True)
    def test_print_plan_annotates_deselected_artifact_track(self, _mock_exists):
        plan = PublishPlan(
            mode="dev",
            branch=None,
            groups=[
                GroupPlan(
                    tag_prefix="",
                    modules=["//modules/java_app"],
                    raw_version="1.0.0",
                    formatted_version="1.0.0",
                    tag=None,
                ),
            ],
        )
        buf = io.StringIO()
        with redirect_stdout(buf):
            print_plan(plan, include=INCLUDE_IMAGES)
        output = buf.getvalue()
        self.assertIn(
            "//modules/java_app:publish (skipped: --include-pub-targets=images)",
            output,
        )


if __name__ == "__main__":
    unittest.main()
