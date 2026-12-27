"""Command-line interface for mint."""

from __future__ import annotations

import argparse
import json
import os
import sys
from dataclasses import asdict
from pathlib import Path

from mint.config import load_config
from mint.engine import INCLUDE_CHOICES, GroupPlan, PublishPlan, build_plan, execute_plan


def main() -> None:
    """Entry point for the mint CLI."""
    parser = argparse.ArgumentParser(
        prog="mint",
        description="Monorepo publish orchestrator — version management and coordinated publishing.",
    )
    parser.add_argument(
        "--mode",
        required=True,
        choices=["dev", "release"],
        help="dev: publish from working tree; release: tag and publish from clean worktree",
    )
    parser.add_argument(
        "--scope",
        default=None,
        help="component set name, Bazel label (//...), or omit for everything",
    )
    parser.add_argument(
        "--branch",
        default=None,
        help="branch to release from (required for release mode without a plan file)",
    )
    plan_file = parser.add_mutually_exclusive_group()
    plan_file.add_argument(
        "--write-plan",
        metavar="FILE",
        help="write the versions of the current checkout to FILE, without building or publishing",
    )
    plan_file.add_argument(
        "--read-plan",
        metavar="FILE",
        help="publish the current checkout with the versions of FILE, without git tags",
    )
    parser.add_argument(
        "--version",
        default=None,
        help="explicit version override (skips git tag resolution)",
    )
    parser.add_argument(
        "--dry-run",
        action="store_true",
        help="print resolved plan without building or publishing",
    )
    parser.add_argument(
        "--include-pub-targets",
        required=True,
        choices=list(INCLUDE_CHOICES),
        help=(
            "which publish-target track(s) to invoke per module: "
            "'artifacts' (Maven/PyPI :publish only), 'images' "
            "(OCI :publish_image only), or 'all' (both, artifact-first). "
            "Required — both registries have non-trivial blast radius "
            "and different audit trails, so the choice is explicit."
        ),
    )

    args = parser.parse_args()

    if args.mode == "release" and not (args.branch or args.write_plan or args.read_plan):
        parser.error("--branch is required for release mode")
    if args.read_plan and (args.branch or args.scope or args.version):
        parser.error("--read-plan takes the scope and the versions from the file")

    # Guard against argument injection: reject values that look like flags.
    for name in ("branch", "scope", "version"):
        value = getattr(args, name)
        if value is not None and value.startswith("-"):
            parser.error(f"--{name} value must not start with '-': {value}")

    # Git sets these for hooks and aliases. They would override the directory
    # that each git command runs in.
    for name in ("GIT_DIR", "GIT_WORK_TREE", "GIT_INDEX_FILE"):
        os.environ.pop(name, None)

    workspace = _resolve_workspace()
    config_path = workspace / ".publish.toml"

    if not config_path.exists():
        print(f"ERROR: {config_path} not found", file=sys.stderr)
        sys.exit(1)

    config = load_config(config_path)

    if args.read_plan:
        groups = json.loads((workspace / args.read_plan).read_text(encoding="utf-8"))
        plan = PublishPlan(mode=args.mode, branch=None, groups=[GroupPlan(**group) for group in groups])
    else:
        plan = build_plan(
            config=config,
            mode=args.mode,
            scope=args.scope,
            branch=args.branch,
            version_override=args.version,
            cwd=workspace,
        )
    if args.write_plan:
        groups = [asdict(group) for group in plan.groups]
        (workspace / args.write_plan).write_text(json.dumps(groups), encoding="utf-8")

    execute_plan(
        plan,
        include=args.include_pub_targets,
        dry_run=args.dry_run or args.write_plan is not None,
        cwd=workspace,
    )


def _resolve_workspace() -> Path:
    """Determine the workspace root.

    When run via ``bazel run``, uses BUILD_WORKSPACE_DIRECTORY.
    Otherwise falls back to walking up from CWD looking for .publish.toml.
    """
    workspace_dir = os.environ.get("BUILD_WORKSPACE_DIRECTORY")
    if workspace_dir:
        return Path(workspace_dir)
    cwd = Path.cwd()
    for parent in [cwd, *cwd.parents]:
        if (parent / ".publish.toml").exists():
            return parent
    return cwd
