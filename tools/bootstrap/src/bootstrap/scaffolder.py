"""Repository scaffolder.

Orchestrates all file operations to generate a new Bazel repository:
direct copies, directory copies, composite section filtering, and
name substitutions.
"""

import os
import shlex
import shutil
import stat
import subprocess
import sys
from collections.abc import Callable, Iterable
from dataclasses import dataclass
from pathlib import Path

from bootstrap.gomod import merge_go_mod, merge_go_sum, merge_go_use_repo
from bootstrap.manifest import (
    BOOTSTRAP_MARKER_FILE,
    UNVERIFIED,
    BootstrapManifest,
    ResolvedFiles,
    all_composite_files,
    compute_orphans,
    effective_excluded_files,
    effective_features,
    enclosing_work_tree,
    feature_npm_packages,
    infer_orphans,
    mark_executables,
    read_bootstrap_inventory,
    read_bootstrap_orphans,
    unignored_files,
    write_bootstrap_marker,
)
from bootstrap.npm import merge_package_json, starter_package_json
from bootstrap.processor import filter_sections, has_user_region, splice_user_region

_PUBLISH_TOML = ".publish.toml"
_BAZELRC = ".bazelrc"
_PNPM_WORKSPACE = "pnpm-workspace.yaml"
_SOURCE_MODULE_DIR = "modules"

# The starter README is rendered (not copied) from a section-markered template
# in the bootstrap tool itself, so the source repo's own README is never shipped.
# Its user-managed intro region is preserved across re-bootstrap like any other
# managed file; ``{{code_dir}}`` is replaced with the chosen module directory.
_README_TEMPLATE = "tools/bootstrap/templates/README.md"
_README_OUTPUT = "README.md"
_CODE_DIR_PLACEHOLDER = "{{code_dir}}"

# A --review hook: given (dst, existing_content, new_content), return True to
# overwrite the file or False to keep what's on disk. None means no review —
# existing files are overwritten (managed files still keep their user region).
ConfirmOverwrite = Callable[[Path, str, str], bool]

# Files that hold the repo's dependencies but cannot hold a user-managed
# region: go and bazel mod tidy rewrite the Go files, and a package.json is
# JSON, which has no comments. A re-bootstrap merges the repo's entries into the
# starter's instead of replacing them (see bootstrap.gomod and bootstrap.npm).
# Each merger takes (rendered, existing, shippable), where shippable is the
# starter's file rendered with every language and feature.
_MERGERS: dict[str, Callable[[str, str, str], str]] = {
    "go.mod": merge_go_mod,
    "go.sum": merge_go_sum,
    "tools/go/go_segment.MODULE.bazel": merge_go_use_repo,
    "package.json": merge_package_json,
    "tools/lint/package.json": merge_package_json,
}


@dataclass
class ScaffoldResult:
    """What a scaffold run manages, and what earlier runs left behind."""

    # Sorted relative paths of every file this run manages.
    files: list[str]
    # Path -> last recorded fingerprint, per manifest.compute_orphans.
    orphans: dict[str, str]


def scaffold_repo(
    *,
    source_root: Path,
    target_path: Path,
    repo_name: str,
    module_dir: str,
    selected_languages: set[str],
    manifest: BootstrapManifest,
    resolved: ResolvedFiles,
    selected_features: set[str] | None = None,
    confirm: ConfirmOverwrite | None = None,
) -> ScaffoldResult:
    """Generate (or re-bootstrap) a Bazel repository at *target_path*.

    The result lists every file this run manages: the copies, each file of a
    copied directory, the composite files (one kept on disk under ``--review``
    is still managed), the seed files (shipped only when absent, managed either
    way) and the README. The marker records them as the repo's
    file inventory. It also lists the orphans: files an earlier run's inventory
    recorded that this run no longer manages.

    *module_dir* is the name of the top-level directory that will hold the
    repo's code (placeholder created empty during scaffolding). Any
    publish-convention reference to the default token in bootstrapped
    config files is rewritten to match.

    *selected_features* drives ``feature:X`` section filtering in composite
    files; defaults to the empty set.

    *confirm*, when provided, gates overwrites of pre-existing files that
    differ from the freshly rendered output (the ``--review`` flow). Without
    it, existing files are overwritten — though managed files always carry
    their ``user-managed`` region forward via splicing, re-bootstrap or not.
    """
    selected_features = effective_features(manifest, selected_features or set())
    target_path.mkdir(parents=True, exist_ok=True)

    # Read the earlier run's tables now: step 7 overwrites the marker. A marker
    # with no inventory is a repo bootstrapped before the inventory existed.
    old_files = read_bootstrap_inventory(target_path)
    old_orphans = read_bootstrap_orphans(target_path)
    predates_inventory = old_files is None and (target_path / BOOTSTRAP_MARKER_FILE).is_file()

    # Build lookup of files to skip during directory copies. Feature-conditional
    # excludes (e.g. tools/cpp/toolchains/ when host_toolchains is off) are
    # folded in here so a gated subdirectory is pruned from its language
    # tool-directory copytree.
    # All composite files, not just the resolved ones: an unselected
    # language's composite file (e.g. a per-language workload generator)
    # must be pruned from its tool-directory copy, not shipped raw.
    composite_abs = {source_root / f for f in all_composite_files(manifest)}
    excluded_abs = {source_root / f for f in effective_excluded_files(manifest, selected_features)}
    skip_abs = composite_abs | excluded_abs

    managed: set[str] = set()
    # The subset written verbatim from the starter, which step 5 renames.
    copied: set[str] = set()

    # A seed the target already has is the repo's own (its resolved lock): keep
    # it, still managed, and leave it out of `copied` so step 5 never touches it.
    seeds = set(manifest.seed_files)

    def _keep_seed(rel: str) -> bool:
        if rel not in seeds or not (target_path / rel).exists():
            return False
        managed.add(rel)
        print(f"    kept existing {rel}")
        return True

    # 1. Direct file copies (core + language + language_files)
    print("  Copying files...")
    for rel in resolved.copy:
        if _keep_seed(rel):
            continue
        dst = target_path / rel
        keep = manifest.npm_starter_packages.get(rel)
        paired = feature_npm_packages(manifest, rel, selected_features)
        if keep is not None:
            keep = [*keep, *paired]
        if rel in _MERGERS and dst.exists():
            # Written by the tool but not a verbatim copy, so step 5 skips it.
            content = starter_package_json((source_root / rel).read_text(encoding="utf-8"), keep)
            existing = dst.read_text(encoding="utf-8")
            if _MERGERS[rel] is merge_package_json:
                merged = merge_package_json(content, existing, content, exact=paired)
            else:
                merged = _MERGERS[rel](content, existing, content)
            managed.add(rel)
            if merged == existing:
                continue
            if confirm is not None and not confirm(dst, existing, merged):
                print(f"    kept existing {rel}")
                continue
            dst.write_text(merged, encoding="utf-8", newline="\n")
            continue
        if keep is not None:
            # A package.json without the packages of the example modules.
            dst.parent.mkdir(parents=True, exist_ok=True)
            dst.write_text(
                starter_package_json((source_root / rel).read_text(encoding="utf-8"), keep),
                encoding="utf-8",
                newline="\n",
            )
            managed.add(rel)
            continue
        if not _confirm_copy(source_root / rel, dst, manifest.original_name, repo_name, confirm):
            # Still the tool's file, but with the repo's content: step 5 must
            # not rename it.
            managed.add(rel)
            print(f"    kept existing {rel}")
            continue
        _copy_file(source_root / rel, dst)
        copied.add(rel)

    # 2. Directory copies (language tool directories)
    print("  Copying tool directories...")

    def _copy_and_record(src: str, dst: str) -> str:
        rel = Path(dst).relative_to(target_path).as_posix()
        if _keep_seed(rel):
            return dst
        copied.add(rel)
        return shutil.copy2(src, dst)

    for rel_dir in resolved.directories:
        src_dir = source_root / rel_dir
        dst_dir = target_path / rel_dir
        kept = unignored_files(source_root, rel_dir)
        keep_abs = {source_root / rel for rel in kept} if kept is not None else None
        shutil.copytree(
            src_dir,
            dst_dir,
            ignore=_make_ignore(skip_abs, keep_abs),
            copy_function=_copy_and_record,
            dirs_exist_ok=True,
        )

    # 3. Composite files — filter sections, splice user-managed regions, and
    #    honor --review before overwriting anything already on disk.
    print("  Processing composite files...")
    for rel in resolved.composite:
        src = source_root / rel
        content = src.read_text(encoding="utf-8")
        filtered = filter_sections(content, selected_languages, selected_features, filename=rel)
        if module_dir != _SOURCE_MODULE_DIR:
            if rel == _PUBLISH_TOML:
                filtered = filtered.replace(
                    f'"{_SOURCE_MODULE_DIR}/**"',
                    f'"{module_dir}/**"',
                )
            elif rel == _BAZELRC:
                # gcc_analyzer scopes -fanalyzer to first-party sources by
                # module-dir prefix; track a renamed module dir.
                filtered = filtered.replace(
                    f"--per_file_copt={_SOURCE_MODULE_DIR}/",
                    f"--per_file_copt={module_dir}/",
                )
            elif rel == _PNPM_WORKSPACE:
                # The package list finds a repo's packages by module-dir
                # prefix; track a renamed module dir.
                filtered = filtered.replace(
                    f"- {_SOURCE_MODULE_DIR}/*",
                    f"- {module_dir}/*",
                )
        dst = target_path / rel
        managed.add(rel)
        filtered = _renamed(filtered, dst, manifest.original_name, repo_name)
        if rel in _MERGERS and dst.exists():
            everything = filter_sections(content, set(manifest.languages), set(manifest.features), filename=rel)
            shippable = _renamed(everything, dst, manifest.original_name, repo_name)
            filtered = _MERGERS[rel](filtered, dst.read_text(encoding="utf-8"), shippable)
        to_write = _resolve_managed(filtered, dst, confirm=confirm)
        if to_write is None:
            print(f"    kept existing {rel}")
            continue
        dst.parent.mkdir(parents=True, exist_ok=True)
        dst.write_text(to_write, encoding="utf-8", newline="\n")
        # Preserve executable bit
        if os.access(src, os.X_OK):
            dst.chmod(dst.stat().st_mode | stat.S_IXUSR | stat.S_IXGRP)

    # 4. Generated starter README — rendered from the bootstrap template,
    #    section-filtered for the selection, with the user-managed intro carried
    #    forward on re-bootstrap.
    print("  Rendering README...")
    _render_readme(
        source_root=source_root,
        target_path=target_path,
        module_dir=module_dir,
        selected_languages=selected_languages,
        selected_features=selected_features,
        original_name=manifest.original_name,
        repo_name=repo_name,
        confirm=confirm,
    )
    managed.add(_README_OUTPUT)

    # 5. Name substitutions in the files copied verbatim, and only those.
    #    Composite files and the README arrive already renamed (see _renamed),
    #    with their user-managed regions left as the user wrote them. Nothing
    #    else under the target is the tool's to rewrite: the user's code and
    #    documents may well mention the starter by name.
    print("  Applying name substitutions...")
    _apply_substitutions(target_path, copied, manifest.original_name, repo_name)
    managed |= copied

    # 6. Create empty placeholder module directory
    (target_path / module_dir).mkdir(exist_ok=True)

    # 7. Record the selection and the file inventory so a re-bootstrap recovers
    #    them exactly. Written after substitutions: its content carries no
    #    original_name to rewrite, and the hashes must be of the final bytes.
    files = sorted(managed)
    orphans = compute_orphans(target_path, module_dir, old_files or {}, old_orphans, files)
    if predates_inventory:
        # Nothing was recorded, so infer once from the filesystem. From the next
        # run on the inventory this run writes makes the answer exact.
        orphans = {**infer_orphans(target_path, module_dir, files), **orphans}
    write_bootstrap_marker(
        target_path, module_dir, selected_languages, selected_features, source_root, files=files, orphans=orphans
    )

    # 8. Git init, unless a repository holds the target already. A nested one
    #    without a commit makes `git add` fail in the outer repository.
    if work_tree := enclosing_work_tree(target_path):
        print(f"  Using the git repository at {work_tree}")
    else:
        print("  Initializing git repository...")
        subprocess.run(["git", "init", "-b", "main"], cwd=target_path, check=True, capture_output=True)  # noqa: S607
    mark_executables(source_root, target_path, files)
    return ScaffoldResult(files=files, orphans=orphans)


def prune_paths(target_path: Path, rel_paths: Iterable[str]) -> list[str]:
    """Delete the *rel_paths* (relative to *target_path*) that exist on disk.

    The counterpart to :func:`scaffold_repo` for re-bootstrap: when a language
    or feature is deselected, its owner-specific artifacts must be removed (see
    :func:`bootstrap.manifest.compute_prune_set`). Directories are deleted
    recursively, files individually. Non-existent entries are ignored, so a
    parent/child overlap is harmless — paths are sorted so a parent
    (``tools/rust``) is removed before its child (``tools/rust/Cargo.toml``),
    leaving the child a no-op. Returns the sorted list actually removed, for the
    caller to report.
    """
    removed: list[str] = []
    for rel in sorted(rel_paths):
        path = target_path / rel
        if path.is_dir() and not path.is_symlink():
            shutil.rmtree(path)
            removed.append(rel)
        elif path.exists() or path.is_symlink():
            path.unlink()
            removed.append(rel)
    return removed


def prunable_orphans(orphans: dict[str, str], declined: Iterable[str], *, include_unverified: bool) -> list[str]:
    """The orphans ``--prune`` may delete, sorted.

    Not a path the user just declined to delete in the deselected-owner prompt
    (*declined*), nor anything under one: the flag must not overrule an answer
    given a moment ago. And not an unverified one, which may be a file the user
    added, unless *include_unverified*: the caller sets it when the user picks
    file by file. Whatever is left out stays listed as an orphan.
    """
    kept = list(declined)
    return sorted(
        rel
        for rel, recorded in orphans.items()
        if (include_unverified or recorded != UNVERIFIED) and not any(rel == d or rel.startswith(f"{d}/") for d in kept)
    )


def prune_orphans(target_path: Path, rel_paths: Iterable[str]) -> list[str]:
    """Delete orphaned files, then every directory that leaves empty.

    Returns the files removed. Empty parents go too, up to but never including
    *target_path*: a directory that only ever held dropped files (a patches
    dir, say) would otherwise linger as an empty shell.
    """
    removed = prune_paths(target_path, rel_paths)
    for rel in removed:
        parent = (target_path / rel).parent
        while parent != target_path and parent.is_dir() and not any(parent.iterdir()):
            parent.rmdir()
            parent = parent.parent
    return removed


# ── Internal helpers ──────────────────────────────────────────────────


def _copy_file(src: Path, dst: Path) -> None:
    """Copy a single file, creating parent directories as needed."""
    dst.parent.mkdir(parents=True, exist_ok=True)
    if src.is_symlink():
        link_target = src.readlink()
        if dst.exists() or dst.is_symlink():
            dst.unlink()
        dst.symlink_to(link_target)
    else:
        shutil.copy2(src, dst)


def _confirm_copy(src: Path, dst: Path, original_name: str, new_name: str, confirm: ConfirmOverwrite | None) -> bool:
    """Whether to copy *src* over *dst*. Under ``--review``, ask when they differ.

    For the files that the manifest lists by name: these are the config files
    that a repo is likely to change. A tool directory is the starter's as a
    whole, and its files are replaced without a question.
    """
    if confirm is None or src.is_symlink() or dst.is_symlink() or not dst.is_file():
        return True
    try:
        existing = dst.read_text(encoding="utf-8")
        new_content = _renamed(src.read_text(encoding="utf-8"), dst, original_name, new_name)
    except UnicodeDecodeError:
        return True
    return existing == new_content or confirm(dst, existing, new_content)


def _make_ignore(skip_abs: set[Path], keep_abs: set[Path] | None = None):
    """Return an ignore callable for shutil.copytree.

    It skips the files in *skip_abs* (composite or excluded files) and, when
    *keep_abs* is given, every file not in it: the starter checkout's
    git-ignored debris, which would otherwise ship and later be reported as an
    orphan. A directory is kept only while it leads to a kept file.
    """
    keep_dirs = {parent for path in keep_abs for parent in path.parents} if keep_abs is not None else set()

    def _ignore(directory: str, names: list[str]) -> set[str]:
        dir_path = Path(directory)
        ignored = set()
        for name in names:
            path = dir_path / name
            if path in skip_abs or (keep_abs is not None and path not in keep_abs and path not in keep_dirs):
                ignored.add(name)
        return ignored

    return _ignore


def _resolve_managed(rendered: str, dst: Path, *, confirm: ConfirmOverwrite | None) -> str | None:
    """Compute the content to write for *dst*, or None to leave it untouched.

    On a fresh target the rendered source is written as-is. When the target
    already exists and both it and the rendered source carry a user-managed
    region, that region is spliced through — so a user's dependency edits
    survive a re-bootstrap while the starter baseline is refreshed. When
    *confirm* is supplied (``--review``) and the result differs from what's on
    disk, the user is asked before the file is overwritten.

    A target that predates its file's user-managed region has nothing to
    splice, so it is replaced like any other file; a note says so, because any
    local edits now belong inside the new region.
    """
    existing = dst.read_text(encoding="utf-8") if dst.exists() else None
    new_content = rendered
    gained_region = existing is not None and has_user_region(rendered) and not has_user_region(existing)
    if existing is not None and has_user_region(rendered) and has_user_region(existing):
        new_content = splice_user_region(rendered, existing)
    if (
        confirm is not None
        and existing is not None
        and existing != new_content
        and not confirm(dst, existing, new_content)
    ):
        return None
    if gained_region and existing != new_content:
        print(f"    note: {dst} had no user-managed region and was replaced.")
        print("          Recover local edits from version control and put them inside the region.")
    return new_content


# ── Generated README ──────────────────────────────────────────────────


def _render_readme(
    *,
    source_root: Path,
    target_path: Path,
    module_dir: str,
    selected_languages: set[str],
    selected_features: set[str],
    original_name: str,
    repo_name: str,
    confirm: ConfirmOverwrite | None,
) -> None:
    """Render the starter README from the bootstrap template into the repo root.

    The template is section-filtered for the selection (so the Pre-commit,
    Publishing, lint, and per-language lock-refresh sections appear only when
    relevant), has its ``{{code_dir}}`` token replaced with *module_dir*, and is
    written through the same managed-overwrite path as composite files — so the
    user-managed intro survives a re-bootstrap and ``--review`` gates overwrites.
    A missing template is a no-op (the rest of the scaffold is unaffected).
    """
    src = source_root / _README_TEMPLATE
    if not src.is_file():
        return
    rendered = filter_sections(
        src.read_text(encoding="utf-8"), selected_languages, selected_features, filename=_README_OUTPUT
    )
    rendered = rendered.replace(_CODE_DIR_PLACEHOLDER, module_dir)
    dst = target_path / _README_OUTPUT
    rendered = _renamed(rendered, dst, original_name, repo_name)
    to_write = _resolve_managed(rendered, dst, confirm=confirm)
    if to_write is None:
        print(f"    kept existing {_README_OUTPUT}")
        return
    dst.write_text(to_write, encoding="utf-8", newline="\n")


# ── Name substitution ─────────────────────────────────────────────────

_TEXT_EXTENSIONS = {
    ".bazel",
    ".bazelrc",
    ".bzl",
    ".cfg",
    ".cjs",
    ".clang-format",
    ".clang-tidy",
    ".cmd",
    ".css",
    ".gitignore",
    # Go cross-package imports embed the module path — substitute or strict-deps breaks.
    ".go",
    ".html",
    ".ini",
    ".js",
    ".json",
    ".md",
    ".mjs",
    ".mod",
    ".patch",
    ".py",
    ".rs",
    ".sh",
    ".sum",
    ".template",
    ".toml",
    ".ts",
    ".tsx",
    ".xml",
    ".yaml",
    ".yml",
}

# Files with no extension that should be treated as text
_TEXT_NAMES = {
    "BUILD",
    "WORKSPACE",
    "MODULE.bazel",
    ".bazelignore",
    ".bazeliskrc",
    ".bazelrc",
    ".bazelversion",
    ".clang-format",
    ".clang-tidy",
    ".gitignore",
    ".prettierignore",
}


def _is_text_file(path: Path) -> bool:
    """Heuristic: is this file likely to be a text file?"""
    if path.name in _TEXT_NAMES:
        return True
    return path.suffix in _TEXT_EXTENSIONS


# ── Lock file refresh ────────────────────────────────────────────────

# Each entry: (language, description, command_args, env_extras)
# command_args is a list; repo_name placeholder {repo} is substituted at runtime.
_LOCK_REFRESH_COMMANDS: list[tuple[str, str, list[str], dict[str, str]]] = [
    (
        "python",
        "Python uv lock",
        ["bazel", "run", "//tools/python:lock.update"],
        {},
    ),
    (
        "java",
        "Java Maven dependencies lock",
        ["bazel", "run", "@{repo}_maven_dependencies//:pin"],
        {"REPIN": "1"},
    ),
    (
        "rust",
        "Rust crate universe sync",
        ["bazel", "fetch", "@crates//..."],
        {"CARGO_BAZEL_REPIN": "1"},
    ),
    (
        "go",
        "Go module tidy",
        ["bazel", "run", "@rules_go//go", "--", "mod", "tidy"],
        {},
    ),
    (
        "js",
        "pnpm lock",
        ["bazel", "run", "//tools/js:pnpm_lock"],
        {},
    ),
]


def _format_cmd(cmd: list[str], env_extras: dict[str, str]) -> str:
    """Render *cmd* with any *env_extras* as a copy-pasteable shell string."""
    parts = [f"{k}={shlex.quote(v)}" for k, v in env_extras.items()]
    parts.extend(shlex.quote(c) for c in cmd)
    return " ".join(parts)


def _run_streaming_command(
    *,
    label: str,
    description: str,
    cmd: list[str],
    env_extras: dict[str, str],
    target_path: Path,
) -> bool:
    """Echo *cmd*, run it with output streamed live, return success bool.

    On failure (non-zero exit or OSError), prints a `Re-run manually:` line
    with the exact command. Does not handle ``KeyboardInterrupt`` — that's
    the caller's responsibility so it can report which step was active.
    """
    cmd_str = _format_cmd(cmd, env_extras)
    run_env = {**os.environ, **env_extras}

    print(f"    [{label}] {description}")
    print(f"    [{label}] $ {cmd_str}", flush=True)
    try:
        result = subprocess.run(  # noqa: S603
            cmd,
            cwd=target_path,
            timeout=600,
            env=run_env,
        )
    except (subprocess.TimeoutExpired, FileNotFoundError, OSError) as e:
        print(f"    [{label}] FAILED ({e})")
        print(f"    [{label}] Re-run manually: cd {target_path} && {cmd_str}")
        return False

    if result.returncode == 0:
        print(f"    [{label}] OK")
        return True
    print(f"    [{label}] FAILED (exit {result.returncode})")
    print(f"    [{label}] Re-run manually: cd {target_path} && {cmd_str}")
    return False


def _exit_on_interrupt(noun: str, label: str | None, cmd_str: str, target_path: Path) -> None:
    """Print a friendly summary of where SIGINT landed and exit 130."""
    print()
    if label is not None:
        print(f"  Interrupted during [{label}] {noun}.")
        print(f"  To resume manually: cd {target_path} && {cmd_str}")
    else:
        print(f"  Interrupted before any {noun} started.")
    sys.exit(130)


def _prepare_for_refresh(lang: str, target_path: Path) -> None:
    """Per-language preconditions before the refresh command runs."""
    # rules_rust crate_universe refuses to write a lockfile at a path that
    # doesn't already exist; an empty file is enough to make it populate.
    if lang == "rust":
        cargo_lock = target_path / "tools" / "rust" / "Cargo.lock"
        if not cargo_lock.exists():
            cargo_lock.parent.mkdir(parents=True, exist_ok=True)
            cargo_lock.touch()


def refresh_lock_files(
    *,
    target_path: Path,
    repo_name: str,
    selected_languages: set[str],
) -> dict[str, bool]:
    """Run lock file refresh commands for each selected language.

    Output streams live so the user sees Bazel/pip progress (these can take
    many minutes on a cold cache). Failures are best-effort — reported but
    do not raise. A Ctrl-C is caught, the active step is reported with a
    manual resume command, and the process exits cleanly with code 130.
    """
    results: dict[str, bool] = {}
    current_lang: str | None = None
    current_cmd_str = ""

    try:
        for lang, description, cmd_template, env_extras in _LOCK_REFRESH_COMMANDS:
            if lang not in selected_languages:
                continue
            cmd = [arg.replace("{repo}", repo_name) for arg in cmd_template]
            current_lang = lang
            current_cmd_str = _format_cmd(cmd, env_extras)
            _prepare_for_refresh(lang, target_path)
            results[lang] = _run_streaming_command(
                label=lang,
                description=description,
                cmd=cmd,
                env_extras=env_extras,
                target_path=target_path,
            )
    except KeyboardInterrupt:
        _exit_on_interrupt("lock refresh step", current_lang, current_cmd_str, target_path)

    return results


# ── Bazel module lock ───────────────────────────────────────────────

# A Bazel command writes MODULE.bazel.lock only for the module extensions it
# evaluates. So no lock refresh command, finalizer or formatter touches the
# entry of an extension that only a dependency uses, and after a re-bootstrap
# that moved the dependency, or Bazel itself, that entry is stale. This command
# evaluates every extension. Renovate runs the same one after an update
# (renovate.json), and `--lockfile_mode=error` in its place is the check.
_MODULE_LOCK_LABEL = "bazel"
_MODULE_LOCK_CMD: list[str] = ["bazel", "mod", "deps", "--lockfile_mode=update"]
_MODULE_LOCK_CHECK_CMD: list[str] = ["bazel", "mod", "deps", "--lockfile_mode=error"]

# An extension can rewrite a file after Bazel recorded its content as an input:
# crate_universe brings Cargo.lock in step with Cargo.toml that way. The lock
# is then stale as written, and the next refresh, which changes no file, is the
# one that holds. Two passes were the most seen; the third is a margin.
_MODULE_LOCK_PASSES = 3


def module_lock_command() -> str:
    """Return the formatted command that refreshes ``MODULE.bazel.lock`` as a whole."""
    return _format_cmd(_MODULE_LOCK_CMD, {})


def _module_lock_is_whole(target_path: Path) -> bool:
    """Whether the check that a repo's CI runs accepts ``MODULE.bazel.lock``."""
    try:
        result = subprocess.run(  # noqa: S603
            _MODULE_LOCK_CHECK_CMD,
            cwd=target_path,
            capture_output=True,
            timeout=600,
            check=False,
        )
    except (subprocess.TimeoutExpired, FileNotFoundError, OSError):
        return False
    return result.returncode == 0


def refresh_module_lock(*, target_path: Path) -> bool:
    """Refresh ``MODULE.bazel.lock`` as a whole, until the check accepts it.

    The caller runs it after every other step that runs Bazel or rewrites a
    file. A refresh can still move an input of the lock itself (see
    ``_MODULE_LOCK_PASSES``), so each pass is checked and a failed check starts
    the next pass. Best-effort and non-fatal; same streaming and Ctrl-C
    semantics as :func:`refresh_lock_files`.
    """
    try:
        for attempt in range(_MODULE_LOCK_PASSES):
            if attempt:
                print(f"    [{_MODULE_LOCK_LABEL}] The refresh moved an input of the lock; refreshing again")
            refreshed = _run_streaming_command(
                label=_MODULE_LOCK_LABEL,
                description="Bazel module lock",
                cmd=list(_MODULE_LOCK_CMD),
                env_extras={},
                target_path=target_path,
            )
            if not refreshed:
                return False
            if _module_lock_is_whole(target_path):
                return True
    except KeyboardInterrupt:
        _exit_on_interrupt("lock refresh step", _MODULE_LOCK_LABEL, module_lock_command(), target_path)
    print(f"    [{_MODULE_LOCK_LABEL}] FAILED ({_format_cmd(_MODULE_LOCK_CHECK_CMD, {})} still rejects the lock)")
    return False


# ── Feature finalizers ──────────────────────────────────────────────

# Each entry: (feature_key, description, command_args, env_extras).
# These run after lock-file refresh, only when the feature is selected
# and the chosen module_dir is non-empty (i.e., there's actual code for
# the finalizer to act on).
_FEATURE_FINALIZERS: list[tuple[str, str, list[str], dict[str, str]]] = [
    (
        "publish",
        "Generate publish targets via gazelle",
        ["bazel", "run", "//:publish_gen"],
        {},
    ),
    (
        "lint",
        "Generate lint_test targets via gazelle",
        ["bazel", "run", "//:lint_gen"],
        {},
    ),
    (
        "profiling",
        "Generate profiling workload targets via gazelle",
        ["bazel", "run", "//:profile_gen"],
        {},
    ),
]


def run_feature_finalizers(
    *,
    target_path: Path,
    module_dir: str,
    selected_features: set[str],
) -> dict[str, bool]:
    """Run per-feature finalizer commands after lock-file refresh.

    Skipped entirely when *module_dir* is empty — finalizers like
    ``publish_gen`` only emit useful output when there's source code to
    scan, and we'd rather not waste 30-60s of a cold gazelle compile on
    a no-op pass. Same streaming/Ctrl-C semantics as
    :func:`refresh_lock_files`.
    """
    if not selected_features:
        return {}

    module_path = target_path / module_dir
    if not module_path.exists() or not any(module_path.iterdir()):
        print(f"  Skipping feature finalizers — {module_dir}/ is empty.")
        print("  Run them once you have code; see 'Next steps' below.")
        return {}

    results: dict[str, bool] = {}
    current_feat: str | None = None
    current_cmd_str = ""

    try:
        for feat, description, cmd_template, env_extras in _FEATURE_FINALIZERS:
            if feat not in selected_features:
                continue
            cmd = list(cmd_template)
            current_feat = feat
            current_cmd_str = _format_cmd(cmd, env_extras)
            results[feat] = _run_streaming_command(
                label=feat,
                description=description,
                cmd=cmd,
                env_extras=env_extras,
                target_path=target_path,
            )
    except KeyboardInterrupt:
        _exit_on_interrupt("feature finalizer", current_feat, current_cmd_str, target_path)

    return results


def feature_finalizer_commands(selected_features: set[str]) -> list[tuple[str, str]]:
    """Return (feature, formatted_command) pairs for the printed `Next steps`
    block, so the user knows how to run finalizers manually."""
    return [
        (feat, _format_cmd(list(cmd), env_extras))
        for feat, _desc, cmd, env_extras in _FEATURE_FINALIZERS
        if feat in selected_features
    ]


# ── Feature removers (re-bootstrap teardown) ─────────────────────────

# Each entry: (feature_key, description, command_args, env_extras).
# These run when a feature is DESELECTED on re-bootstrap, before its tool
# directories are pruned, to undo generation a finalizer had scattered into
# the user's own BUILD files. lint_gen's -lint_remove reaps every generated
# lint_test rule repo-wide; without it those rules would dangle once
# tools/lint/ (and its linters.bzl load target) is deleted.
_FEATURE_REMOVERS: list[tuple[str, str, list[str], dict[str, str]]] = [
    (
        "lint",
        "Strip generated lint_test targets",
        ["bazel", "run", "//:lint_gen", "--", "-lint_remove"],
        {},
    ),
    (
        "publish",
        "Strip generated publish targets",
        ["bazel", "run", "//:publish_gen", "--", "-publish_remove"],
        {},
    ),
    (
        "profiling",
        "Strip generated profiling workload targets",
        ["bazel", "run", "//:profile_gen", "--", "-profiling_remove"],
        {},
    ),
]


def run_feature_removers(
    *,
    target_path: Path,
    module_dir: str,
    removed_features: set[str],
) -> dict[str, bool]:
    """Run per-feature teardown for features deselected on re-bootstrap.

    The drop-side mirror of :func:`run_feature_finalizers`: a generator like
    ``lint_gen`` strips the rules it had emitted into user BUILD files. Must run
    *before* the feature's tool directories are pruned (the generator binary
    lives in them) and before scaffolding re-renders ``MODULE.bazel`` — i.e. on
    the still-intact target. Skipped when *module_dir* is empty (no user code ⇒
    nothing was generated to strip). Same streaming / Ctrl-C semantics as
    :func:`run_feature_finalizers`.
    """
    if not removed_features:
        return {}

    module_path = target_path / module_dir
    if not module_path.exists() or not any(module_path.iterdir()):
        print(f"  Skipping feature removers — {module_dir}/ is empty.")
        return {}

    results: dict[str, bool] = {}
    current_feat: str | None = None
    current_cmd_str = ""

    try:
        for feat, description, cmd_template, env_extras in _FEATURE_REMOVERS:
            if feat not in removed_features:
                continue
            cmd = list(cmd_template)
            current_feat = feat
            current_cmd_str = _format_cmd(cmd, env_extras)
            results[feat] = _run_streaming_command(
                label=feat,
                description=description,
                cmd=cmd,
                env_extras=env_extras,
                target_path=target_path,
            )
    except KeyboardInterrupt:
        _exit_on_interrupt("feature remover", current_feat, current_cmd_str, target_path)

    return results


def feature_remover_commands(removed_features: set[str]) -> list[tuple[str, str]]:
    """Return (feature, formatted_command) pairs for the removers that apply to
    *removed_features*, so the review screen can tell the user which generated
    targets will be stripped before pruning."""
    return [
        (feat, _format_cmd(list(cmd), env_extras))
        for feat, _desc, cmd, env_extras in _FEATURE_REMOVERS
        if feat in removed_features
    ]


# Run last so they clean up any BUILD output that publish_gen / lint_gen may
# have emitted, plus what section-marker stripping leaves behind. Rendering
# keeps blank lines faithful (see processor.filter_sections), but it cannot
# re-run a formatter: dropping a language merges gofmt alignment groups and can
# empty a composite literal, and neither shape is visible in the source repo —
# only in a scaffold. The repo's own formatters settle both.
_FORMAT_CMDS: list[tuple[str, str, list[str]]] = [
    ("buildifier", "Format Bazel files", ["bazel", "run", "//:buildifier.fix"]),
    ("format", "Format source files", ["bazel", "run", "//tools/format:format"]),
]


def run_formatters(*, target_path: Path) -> dict[str, bool]:
    """Run the scaffold's own formatters over it. Best-effort, non-fatal."""
    results: dict[str, bool] = {}
    for label, description, cmd in _FORMAT_CMDS:
        try:
            results[label] = _run_streaming_command(
                label=label,
                description=description,
                cmd=list(cmd),
                env_extras={},
                target_path=target_path,
            )
        except KeyboardInterrupt:
            _exit_on_interrupt("formatting", label, _format_cmd(cmd, {}), target_path)
    return results


def formatter_commands(labels: Iterable[str]) -> list[str]:
    """Return the formatted commands for *labels*, for the `Next steps` block."""
    wanted = set(labels)
    return [_format_cmd(list(cmd), {}) for label, _desc, cmd in _FORMAT_CMDS if label in wanted]


def _renamed(content: str, dst: Path, original_name: str, new_name: str) -> str:
    """*content* with the repo name substituted, as step 5 would leave *dst*.

    Done before a rendered file is compared with the one on disk, which already
    carries the new name. Otherwise ``--review`` shows every line that mentions
    the repo as a change back to the starter's name, and asks about files that
    would not change at all. Same text-file rule as :func:`_apply_substitutions`,
    so the two never disagree.
    """
    return content.replace(original_name, new_name) if _is_text_file(dst) else content


def _apply_substitutions(target_path: Path, rel_paths: Iterable[str], original_name: str, new_name: str) -> None:
    """Replace original_name with new_name in the text files among *rel_paths*.

    Only the files named: a walk of the whole target would also rewrite the
    user's own code and documents. A symlink is skipped, so nothing is written
    through it into a file that is not in the list.
    """
    for rel in rel_paths:
        path = target_path / rel
        if path.is_file() and not path.is_symlink() and _is_text_file(path):
            try:
                content = path.read_text(encoding="utf-8")
            except (UnicodeDecodeError, PermissionError):
                continue
            if original_name in content:
                path.write_text(content.replace(original_name, new_name), encoding="utf-8", newline="\n")
