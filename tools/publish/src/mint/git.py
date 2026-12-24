"""Git operations for mint.

Tag-based version queries, tag creation/deletion, and push.
All functions accept an optional cwd parameter for worktree support.
"""

from __future__ import annotations

import subprocess
from pathlib import Path


def get_last_tag(prefix: str = "", ref: str = "HEAD", cwd: Path | None = None) -> str | None:
    """Find the most recent tag matching {prefix}v* that ref contains.

    Skips tags with a further path, e.g. "vendor/v1.0.0" for an empty prefix.
    If a commit has more than one tag, takes the highest version.

    Returns the full tag string (e.g. "v1.2.3" or "backend/v1.0.0"),
    or None if no matching tag exists.
    """
    pattern = f"{prefix}v*"
    describe = ["git", "describe", "--tags", "--match", pattern, "--exclude", f"{pattern}/*", "--abbrev=0", ref]
    found = subprocess.run(describe, capture_output=True, text=True, check=False, cwd=cwd)
    if found.returncode != 0:
        return None
    commit = f"{found.stdout.strip()}^{{commit}}"
    # The suffix setting sorts v1.2.3-rc1 below v1.2.3.
    list_tags = ["git", "-c", "versionsort.suffix=-", "tag", "--sort=-version:refname"]
    tags = subprocess.run(
        [*list_tags, "--points-at", commit, "--list", pattern],
        capture_output=True,
        text=True,
        check=True,
        cwd=cwd,
    ).stdout.splitlines()
    return next(tag for tag in tags if "/" not in tag.removeprefix(prefix))


def get_git_count(from_ref: str | None = None, ref: str = "HEAD", cwd: Path | None = None) -> int:
    """Count the commits of ref since from_ref (or all of them if None)."""
    cmd = ["git", "rev-list", "--count", f"{from_ref}..{ref}" if from_ref else ref]
    result = subprocess.run(cmd, capture_output=True, text=True, check=True, cwd=cwd)
    return int(result.stdout.strip())


def get_git_commit(cwd: Path | None = None) -> str:
    """Return abbreviated commit hash of HEAD."""
    result = subprocess.run(
        ["git", "rev-parse", "--short", "HEAD"],
        capture_output=True,
        text=True,
        check=True,
        cwd=cwd,
    )
    return result.stdout.strip()


def get_workspace_subdir(cwd: Path | None = None) -> str:
    """Return the path of cwd below the git top level.

    Ends with a slash (e.g. "backend/"), or is empty at the top level.
    """
    result = subprocess.run(
        ["git", "rev-parse", "--show-prefix"],
        capture_output=True,
        text=True,
        check=True,
        cwd=cwd,
    )
    return result.stdout.removesuffix("\n")


def create_tag(tag: str, cwd: Path | None = None) -> None:
    """Create a lightweight local tag."""
    subprocess.run(["git", "tag", "--", tag], capture_output=True, text=True, check=True, cwd=cwd)


def delete_tag(tag: str, cwd: Path | None = None) -> None:
    """Delete a local tag. Ignores errors if tag doesn't exist."""
    subprocess.run(["git", "tag", "-d", "--", tag], capture_output=True, text=True, check=False, cwd=cwd)


def push_tags(tags: list[str], remote: str = "origin", cwd: Path | None = None) -> None:
    """Push specific tags to a remote."""
    if not tags:
        return
    subprocess.run(
        ["git", "push", remote, "--"] + tags,
        capture_output=True,
        text=True,
        check=True,
        cwd=cwd,
    )


def validate_branch_exists(branch: str, remote: str = "origin", cwd: Path | None = None) -> None:
    """Verify that a remote branch exists. Raises on failure."""
    ref = f"refs/remotes/{remote}/{branch}"
    result = subprocess.run(
        ["git", "rev-parse", "--verify", ref],
        capture_output=True,
        text=True,
        check=False,
        cwd=cwd,
    )
    if result.returncode != 0:
        raise ValueError(
            f"Branch '{branch}' not found on remote '{remote}'. Ensure the branch exists and has been fetched."
        )


def tag_version_string(prefix: str, version: str) -> str:
    """Format a version into a tag string.

    Examples:
        ("", "1.2.3")           -> "v1.2.3"
        ("backend/", "1.0.0")   -> "backend/v1.0.0"
    """
    return f"{prefix}v{version}"


def parse_tag_version(tag: str, prefix: str = "") -> str:
    """Extract the version string from a tag.

    Strips the prefix and leading 'v'.

    Examples:
        ("v1.2.3", "")             -> "1.2.3"
        ("backend/v1.0.0", "backend/") -> "1.0.0"
    """
    expected_prefix = f"{prefix}v"
    if not tag.startswith(expected_prefix):
        raise ValueError(f"Tag '{tag}' does not match expected prefix '{expected_prefix}'")
    return tag[len(expected_prefix) :]
