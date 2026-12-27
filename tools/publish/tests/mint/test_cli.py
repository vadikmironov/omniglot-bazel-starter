"""Tests for mint.cli module."""

import io
import os
import tempfile
import unittest
from contextlib import redirect_stderr, redirect_stdout
from pathlib import Path
from unittest.mock import patch

from mint.cli import main
from mint.engine import GroupPlan, PublishPlan


class TestMain(unittest.TestCase):
    def test_git_variables_of_a_hook_or_alias_are_dropped(self):
        workspace = Path(tempfile.mkdtemp())
        (workspace / ".publish.toml").touch()
        environ = {
            "BUILD_WORKSPACE_DIRECTORY": str(workspace),
            "GIT_DIR": "/elsewhere/.git",
            "GIT_WORK_TREE": "/elsewhere",
            "GIT_INDEX_FILE": "/elsewhere/.git/index",
        }
        seen = {}
        with (
            patch.dict(os.environ, environ),
            patch("sys.argv", ["mint", "--mode", "dev", "--include-pub-targets", "all"]),
            patch("mint.cli.load_config"),
            patch("mint.cli.build_plan", side_effect=lambda **_: seen.update(os.environ)),
            patch("mint.cli.execute_plan"),
        ):
            main()
        self.assertEqual(seen["BUILD_WORKSPACE_DIRECTORY"], str(workspace))
        self.assertEqual({name for name in seen if name in environ}, {"BUILD_WORKSPACE_DIRECTORY"})

    def _release(self, workspace: Path, *args: str) -> None:
        with (
            patch.dict(os.environ, {"BUILD_WORKSPACE_DIRECTORY": str(workspace)}),
            patch("sys.argv", ["mint", "--mode", "release", "--include-pub-targets", "artifacts", *args]),
            patch("mint.cli.load_config"),
            patch("mint.engine._bazel_target_exists", return_value=False),
            redirect_stdout(io.StringIO()),
        ):
            main()

    def test_plan_file(self):
        """One run writes the versions. Another run publishes them from the checkout, without git."""
        workspace = Path(tempfile.mkdtemp())
        (workspace / ".publish.toml").touch()
        groups = [
            GroupPlan("", ["//modules/a"], "1.2.3", "1.2.3", "v1.2.3"),
            GroupPlan("tools/", ["//modules/b"], "2.0.0", "2.0.0", "tools/v2.0.0"),
        ]
        with patch("mint.engine._run_publish") as mock_run:
            with patch("mint.cli.build_plan", return_value=PublishPlan("release", None, groups)):
                self._release(workspace, "--write-plan", "plan.json")
            mock_run.assert_not_called()
            self._release(workspace, "--read-plan", "plan.json")
        self.assertEqual(
            [call.args for call in mock_run.call_args_list],
            [
                ("//modules/a:publish", "1.2.3", "release", "v1.2.3"),
                ("//modules/b:publish", "2.0.0", "release", "tools/v2.0.0"),
            ],
        )

    def test_release_needs_a_branch_or_a_plan(self):
        for args in ([], ["--read-plan", "plan.json", "--version", "1.2.3"]):
            with self.subTest(args), redirect_stderr(io.StringIO()), self.assertRaises(SystemExit):
                self._release(Path(tempfile.mkdtemp()), *args)


if __name__ == "__main__":
    unittest.main()
