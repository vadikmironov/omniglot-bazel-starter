"""Tests for mint.cli module."""

import os
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from mint.cli import main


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


if __name__ == "__main__":
    unittest.main()
