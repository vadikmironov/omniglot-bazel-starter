# Bootstrap

Scaffold a brand-new Bazel polyglot monorepo from this starter, shipping only the languages and features you choose. Re-run it on a repo it already scaffolded to refresh the baseline or change the selection.

## Usage

Run from the root of this repository:

```bash
# Interactive — prompts for every choice
bazel run //tools/bootstrap

# Review mode — show a diff and confirm before overwriting any file that
# differs from the starter, and inspect each path before it is pruned on
# a re-bootstrap
bazel run //tools/bootstrap -- --review
```

Review mode asks about the files that the starter ships one by one: the config files at the root, the section-filtered files and the README. The files of a tool directory such as `tools/python` are the starter's as a whole, and it replaces them without a question.

## What it asks

1. **Target directory** — where the new repo is created (defaults next to this one).
2. **Repository name** — substituted for `omniglot-bazel-starter` throughout (module name, labels, repo names).
3. **Languages** — any subset of Python, Rust, C++, Java, Go, JavaScript/TypeScript.
4. **Optional features:**
   - `lint` — the full static-analysis pipeline (the `rules_lint` aspects incl. ty, bandit, ESLint, Go `nogo`) plus the `lint_gen` rule generator.
   - `publish` — the `publish_gen` Gazelle extension that emits `:publish` targets for Maven / PyPI / generic registries.
   - `electron` — the `electron_app` rule and the Electron archives, for desktop apps in JavaScript/TypeScript.
   - `host_toolchains` — the toolchains that use what is installed on the machine, for each selected language (host GCC/Clang, host Python, host JDK, local Go SDK). These are machine-specific, so they're opt-in; the hermetic defaults always ship. No-op for Rust and JavaScript/TypeScript. Before it was renamed, this feature was `custom_toolchains`; a re-bootstrap reads the old name as `host_toolchains`.
   - `vendor_toolchains` — vendor toolchains on top of `host_toolchains`: the Amazon Corretto JDKs (local and remote) and the downloaded, pinned xPack GCC and LLVM Clang (`gcc_remote`, `clang_remote`).

   A feature auto-adds any language or feature it requires.
5. **Code directory** — the top-level dir that holds your modules/services/apps (default `modules`).

## What it does

After you confirm the review screen, it:

1. Copies a **filtered** subset of this repo — only the files and tool dirs for the selected languages and features — into the target directory.
2. Generates a starter `README.md` — initial Bazelisk install, common repo commands, and other useful information on developer's setup. Its intro is a user-managed region you can edit; a re-bootstrap refreshes the rest but keeps your intro.
3. Rewrites the module name everywhere, and runs `git init` in the target directory if no git repository holds it already.
4. Optionally refreshes dependency lock files for the selected languages (needs network + Bazel).
5. Runs per-feature finalizers (`lint_gen`, `publish_gen`), then formats the generated repo with its own `//:buildifier.fix` and `//tools/format:format`.
6. If you accepted step 4, refreshes `MODULE.bazel.lock` as a whole with `bazel mod deps --lockfile_mode=update`. Each step before it refreshes only the entries of the module extensions that it evaluates. The tool repeats the refresh until `bazel mod deps --lockfile_mode=error` accepts the lock.

It finishes by printing your next steps (`cd …`, `bazel build //...`, `bazel test //...`).

## Re-bootstrapping

Point the tool at a directory it previously scaffolded and it detects the earlier selection from the `.omniglot_bootstrap.toml` marker it writes there. From a detected repo you can:

- **Refresh** the starter baseline in place — edits you made inside `BEGIN/END user-managed` regions are carried forward, and your resolved lock files (`uv.lock`, `Cargo.lock`, `maven_install.json`, `pnpm-lock.yaml`) are kept rather than replaced by the starter's; the lock refresh regenerates them. Your npm packages are merged into the starter's root `package.json`, which cannot hold a user-managed region because JSON has no comments: the packages and the keys that you added stay, and a tool of the starter gets the higher version where both sides have a plain one. The same holds for `tools/lint/package.json`, which has ESLint and its plugins. Your Go dependencies are merged into the starter's `go.mod`, `go.sum` and `use_repo(go_deps, …)`: requirements, replacements and tools you added stay, at the higher version where both sides have one, or
- **Change** the selection — checking a language/feature adds it, unchecking removes it. Files owned solely by a removed language/feature are pruned after an explicit confirmation (or, with `--review`, a per-path selector). A removed `lint` or `publish` feature also has its generated rules torn down across your BUILD files first.

The starter itself also changes: a file it shipped last time can be gone or renamed now. Every re-bootstrap lists such orphans, each marked `unmodified` or `modified locally` (it differs from what the tool last wrote, which a formatter or a dependency bot causes as readily as a hand edit). Nothing is deleted unless you pass `--prune`; add `--review` to choose per file. Your code directory is never examined. A repo bootstrapped before this inventory existed has nothing recorded, so its first re-bootstrap lists, as possibly left over, any file in a tool directory that the starter does not ship; one of those may be a file of yours, so `--prune` deletes them only together with `--review`. To keep an orphan and stop the report, delete its line from the `[orphans]` table in `.omniglot_bootstrap.toml`.

## Internals

The manifest format, the section-marker filtering engine, and how to add a language or feature are documented in [AGENTS.md](AGENTS.md).
