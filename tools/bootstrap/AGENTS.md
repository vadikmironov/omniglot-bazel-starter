# Bootstrap module — agent guide

Scaffolds (or re-bootstraps) a new Bazel polyglot monorepo from this starter,
shipping only the languages and optional features the user selects.

## Entry point & flow

`bazel run //tools/bootstrap` → `src/bootstrap/cli.py`. It asks for target dir,
repo name, languages, optional features, and code dir; then copies a *filtered*
subset of this repo into the target, rewrites the module name, runs `git init`
(only when no git work tree holds the target: `enclosing_work_tree`), and
(optionally) refreshes lock files and runs per-feature finalizers.

The last step that runs Bazel is `refresh_module_lock`
(`bazel mod deps --lockfile_mode=update`). A Bazel command writes `MODULE.bazel.lock`
only for the module extensions that it evaluates, and this one evaluates them all.
Put each new step that runs Bazel before it.

A refresh can make the lock stale as it writes it: crate_universe rewrites
`Cargo.lock` after Bazel recorded the file as an input. So `refresh_module_lock`
checks each refresh with `--lockfile_mode=error`, and refreshes again if the
check fails.

## Files

- `bootstrap_manifest.toml` — single source of truth for what ships where.
- `src/bootstrap/manifest.py` — loads the manifest; `resolve_files()` computes the
  file set for a selection; `effective_excluded_files()` applies feature-conditional excludes.
- `src/bootstrap/processor.py` — the section-marker filter (`filter_sections`) and
  user-managed region splicing (`splice_user_region`).
- `src/bootstrap/npm.py` — the re-bootstrap merge for a `package.json`, which is JSON
  and so cannot carry a user-managed region, and the filter that gives a scaffold the
  starter's root `package.json` without the packages of the example modules.
- `src/bootstrap/gomod.py` — re-bootstrap merges for the three files holding a
  repo's Go dependencies (`go.mod`, `go.sum`, the `use_repo(go_deps, …)` call),
  which Go's and Bazel's tidy commands rewrite, so they cannot carry a
  user-managed region. The scaffolder's `_MERGERS` routes them here.
- `src/bootstrap/scaffolder.py` — orchestrates copy → filter → render-README →
  substitute → git, then lock-file refresh and `_FEATURE_FINALIZERS` (e.g.
  `publish_gen`, `lint_gen`). Composite files and the README are renamed
  (`_renamed`) *before* they are compared with the file on disk, which already
  carries the new name; otherwise `--review` reports every mention of the repo as
  a change back to the starter's name. The substitute step then renames the
  files copied verbatim in this run, and nothing else: it never walks the
  target, so the user's code, documents and orphans keep any mention of the
  starter, and so does the content of a user-managed region. A directory copy ships only what git does not ignore
  in the starter checkout (`manifest.unignored_files`: tracked files plus
  untracked ones no ignore rule matches), so `__pycache__` and the like stay
  behind while uncommitted work still ships. Outside a git checkout it ships
  everything. A `[seed]` file (a lock resolved from a manifest with a
  user-managed region or, for `pnpm-lock.yaml`, from the merged `package.json`)
  ships only into a target without one: a kept seed stays
  managed, so it is never an orphan, but is neither overwritten nor renamed.
  `_render_readme` filters `templates/README.md` for the
  selection, swaps the `{{code_dir}}` token, and writes `README.md` through the same
  managed-overwrite path as composite files (user-managed intro preserved on re-bootstrap).
- `templates/README.md` — section-markered template for the *generated* repo README.
  It is rendered, not shipped, so the source repo's own `README.md` never reaches a
  scaffolded repo. Carries `#`-style `lang:`/`feature:` markers (stripped at render)
  plus an HTML-comment `user-managed` intro region (survives into the output).
- `src/bootstrap/detect.py` — re-bootstrap detection. *Authoritative, not heuristic*: name
  from `MODULE.bazel`, everything else from the `.omniglot_bootstrap.toml` marker
  (`manifest.read_bootstrap_marker`). No marker ⇒ `None` (treated as a fresh repo, user is
  asked) — there is deliberately no filesystem-guessing fallback.
- `tests/` — run with `PYTHONPATH=src python3 tests/<file>.py` (pure Python, no Bazel needed).

## Re-bootstrap override (changing the selection)

Every scaffold writes a `.omniglot_bootstrap.toml` marker (`[repo]` →
`module_dir`, `languages`, `features`, `bootstrapped_at`, `starter_revision`)
via `manifest.write_bootstrap_marker`, rewritten on each re-bootstrap.
`detect.detect_repo` reads it back exactly, so re-bootstrap never guesses the
code dir or selection from the filesystem.

The last two are **provenance, write-only** — nothing reads them, and they exist
so a generated file that predates a starter change can be identified without
resorting to file mtimes and `git log -S`. `starter_revision` is the source
checkout's HEAD (suffixed `-dirty` when it had uncommitted changes), and is
omitted entirely when the source is not a git checkout — scaffolding from an
unpacked tarball is legitimate, so it records nothing rather than a guess.
`git -C <starter> diff <starter_revision>..HEAD -- <path>` then answers "what
changed in this file since that scaffold?" directly.

The marker also carries a `[files]` table: the **file inventory**, one entry per
file the tool manages (`scaffold_repo` returns the list — copies, each file of a
copied directory, composite files, the README), mapped to
`manifest.file_fingerprint`: `sha256:<hex>`, or `symlink:<target>`. The CLI
rewrites the marker at the very end of the run, because the lock refresh,
finalizers and formatters rewrite managed files after the scaffold step, and a
fingerprint must describe the file as the run left it.
`manifest.read_bootstrap_inventory` reads the table back; `None` means the marker
predates the inventory, which is not the same as an empty table. A write added
to `scaffold_repo` must add its path to the returned list —
`test_inventory_is_every_file_the_scaffold_leaves` fails otherwise.

**Orphans** are what the inventory is for. `scaffold_repo` reads the old `[files]`
and `[orphans]` before it overwrites the marker, and `manifest.compute_orphans`
returns every path in either that this run does not manage, is still on disk, and
is not under the module dir. That covers a file the starter dropped or renamed
(the tool directories are copied wholesale, so this is common) and a deselected
owner's files the user declined to prune. They are written to `[orphans]` with the
fingerprint last *recorded*, not the current one: the next `[files]` no longer
lists them, so without the table an orphan would be forgotten one run later, and
the recorded fingerprint is what `orphan_status` compares against. An entry
leaves when the file is deleted, leaves the disk, or ships again.

The CLI lists orphans on every run and deletes only under `--prune`
(`scaffolder.prune_orphans`, which also removes directories it empties), before
the lock refresh and formatters so they run on the tree the repo keeps.
`--prune` takes modified orphans too — the repo is under version control — but
never a path the user declined in the deselected-owner prompt of the same run
(`scaffolder.prunable_orphans`).

A marker that predates the inventory has nothing to compare against, so that one
run infers from the filesystem instead (`manifest.infer_orphans`): any file under
a directory the scaffold writes into — the first two components of the managed
paths, so each `tools/<name>` and never the repo root or the module dir — that
the scaffold does not write and the target's `.gitignore` does not cover. A file
the user added there looks the same as one the starter dropped, so each is
recorded as `unverified` instead of with a fingerprint, listed under its own
heading, and excluded from `--prune` unless `--review` lets the user decide file
by file. The run writes an inventory, so inference never happens twice.

On a detected repo, `_reuse_detected` reuses the detected languages/features by
default, but offers to **change** them: it re-presents both checkboxes
pre-checked with the detected set (uncheck = remove, check = add), then
re-promotes any language a selected feature `requires` (`_promote_for_features`,
shared with `_ask_fresh` — no auto-demotion; the checkbox is the truth).

*Adds* just flow through normal resolution + scaffolding. *Removals* need
deletion (the scaffolder only writes): `manifest.compute_prune_set(old_langs,
old_feats, new_langs, new_feats)` returns the orphaned paths — the
`copy ∪ directories ∪ composite` diff (owner-exclusive files/dirs/composite;
*always-shipped* composite like `MODULE.bazel` stays in both sets and is merely
re-rendered) **plus** the `effective_excluded_files` delta (for
`when_feature_absent` configs like `tools/cpp/toolchains` that hide inside a
surviving language dir). `run` filters that to on-disk paths and, after an
explicit confirm (or per-path `--review` selector), deletes them via
`scaffolder.prune_paths` before scaffolding. Composite files that *survive*
self-heal — deselected `feature:`/`lang:` sections vanish on re-render.

A *deselected* feature whose finalizer scattered rules into the user's own
BUILD files needs teardown those diffs can't reach: `run_feature_removers`
(the `_FEATURE_REMOVERS` table) runs **before** the prune, on the still-intact
target. `lint` → `bazel run //:lint_gen -- -lint_remove` reaps every generated
`lint_test` rule before `tools/lint/` (its `linters.bzl` load target) is
deleted; `publish` → `bazel run //:publish_gen -- -publish_remove` reaps every
`:publish` / `:publish_image` rule before `tools/publish/` is deleted. Both
extensions gate the reap behind a `removeAll` flag (`lang.go`) wired to a
`computeEmpty` over the kinds they own. The *add* side needs nothing new — the
existing `_FEATURE_FINALIZERS` already runs `lint_gen` / `publish_gen` whenever
the feature is selected. For the same reason `publish_images` has no remover: when
only it is deselected, the `publish_gen` finalizer reaps every `:publish_image` rule.

## Manifest sections

- `[core]` — files/dirs always shipped. `directories` includes `tools/setup` (the
  Bazelisk installer) — every repo needs Bazel regardless of language/feature choice.
- `[languages.X]` — per-language root files + tool dirs (shipped iff X selected).
- `[features.X]` — opt-in capabilities. May declare `requires` (languages auto-promoted),
  `directories`, `files`, `composite_files`, `[features.X.composite_language_files]`
  (per-language composite files gated on feature **AND** language — e.g. lint's per-language
  gazelle generators), and `[features.X.npm_packages]` (the packages of a `package.json`
  that go with the feature). Current: `publish` (requires `go`+`python`), `lint` (requires `go`),
  `publish_images` and `publish_github` (`requires_features = ["publish"]`), `coverage`,
  `profiling` (requires `rust`+`go`+`python`), `electron` (requires `js`; owns
  `tools/electron`, the `feature:electron` include in `MODULE.bazel` and the `electron`
  package of the root `package.json`), `host_toolchains`, `vendor_toolchains`
  (`requires_features = ["host_toolchains"]`) and `remote_cache` (the last three take no
  `requires` and own no plain files — they gate via markers/excludes; see below).
  `requires_features` lists features that a feature needs: `effective_features()` adds
  them, and the CLI prints a note. `former_names` lists earlier keys of a renamed feature:
  `read_bootstrap_marker` maps them to the current key. `split_from` names the feature that
  this one was a part of: a marker from before the split reads back as both. The marker is
  from before the split if its inventory lists a file of the new feature's
  `[exclude.when_feature_absent]` group, or if it has no inventory.
- `[language_files]` — individual files in shared dirs, keyed by comma-tag (OR over languages).
- `[composite]` — files always run through the section filter (always shipped).
- `[composite_language_files]` — composite files shipped only when their language is
  selected. Keys may be comma OR-tags: `.clang-format` is keyed `cpp,java` (clang-format
  formats only those), and `.pre-commit-config.yaml` rides with `python` (the pre-commit
  binary is installed from the Python `.venv`). A composite file here with a `lang:core`
  section therefore won't leak that section into selections that exclude its owner.
- `[exclude]` — files never shipped. `[exclude.when_feature_absent].FEAT` drops files when
  FEAT is not selected, layered on top of language ownership (→ "language AND feature").
- `[substitutions]` — rewrites `original_name` to the repo name in every text file.

## Section-marker engine (`processor.filter_sections`)

Composite files carry markers that are consumed (stripped) at scaffold time:

```
# --- BEGIN lang:python ---        (// also accepted, e.g. go.mod / JSON-ish)
...
# --- END lang:python ---
```

In Markdown, use the HTML-comment form so that the markers do not render:
`<!-- --- BEGIN feature:vendor_toolchains --- -->`.

Tag grammar — two operators, distinct precedence:

- comma = **OR** within a predicate: `lang:cpp,java`
- space = **AND** between predicates: `feature:lint lang:python`

So `lang:cpp,java feature:lint` means "(cpp OR java) AND lint". Predicates are
`lang:core` (always in), `lang:<x>`, `feature:<x>`, or `exclude` (always out).

Rules: sections must **not nest** — a multi-condition tag expresses what nesting
otherwise would; the END marker must repeat the BEGIN tag; a stray/mismatched/unclosed
marker raises `ValueError`.

Stripping must leave the scaffold **formatter-clean**, since its CI runs
`format.check` on day one. Rendering is blank-neutral (stripped material merges the
blank runs around it into one, so surviving code keeps the spacing its formatter
chose), but it cannot re-run a formatter — so authoring has to anticipate two Go
shapes. A marker comment breaks a gofmt alignment group in *this* repo and not in a
scaffold, so per-language entries in a `const`/`var` block get a blank line between
them (`gazelle/kinds.go`); and a literal whose entries are all gated renders as an
empty `x{\n}` nothing in the filter can settle. The bootstrap's closing
`//tools/format:format` + `//:buildifier.fix` pass absorbs that residue — which is
also why neither shape is worth guarding in the bootstrap's own tests.

Markers live in files that other tools rewrite, and those tools do not know about them.
`bazel mod tidy` appends new repos to the *last* `use_repo()` call for an extension, and
`go mod tidy` sorts require blocks with each line's comments attached — so a new entry can
land inside a region and vanish from scaffolds, and deleting the line an END marker is
attached to takes the marker with it. Read the diff after either command.

`# --- BEGIN/END user-managed ---` regions are *not* filtered — they survive into the
output and their body is carried forward on re-bootstrap, so user edits persist. The
marker also accepts `//` and a Markdown HTML-comment form
(`<!-- --- BEGIN user-managed --- -->`) so the generated README can host one without
rendering it as a heading.

The root `BUILD` carries one such region (just after `package(...)`) wrapping a
`_BUILDIFIER_EXCLUDES` constant that the buildifier targets consume. Scaffolded
repos drop their repo-specific Gazelle directives (`# gazelle:exclude <dir>`) and
buildifier exclude tweaks there so they survive re-bootstrap while the rule
definitions stay template-managed. The root `MODULE.bazel` carries one at its end
for a repo's own `bazel_dep`, override and `include` entries, for example the
segment of a language that the starter does not ship. `.clang-tidy` carries one at
the tail of its `Checks` list for project-specific check globs — the list is a YAML
sequence rather than the usual folded string precisely so the marker lines are
comments, not content.

## Language vs. feature gating (mental model)

- **Formatters** (ruff-format, clang-format, rustfmt, gofumpt) come from toolchains /
  Bazel binaries — always on per language, no external deps. Prettier, for `js`, is the
  exception: it is an npm package in the root `package.json`.
- The **`lint` feature** owns *all* static analysis: the rules_lint aspects
  (ruff / ty / clang-tidy / clippy / pmd / spotbugs / eslint), bandit, Go `nogo`,
  and the gazelle `lint_gen` autogen. Lint OFF ⇒ none of those and none of their deps
  (no pmd/spotbugs Maven, no ruff/bandit/ty pip, no nogo registration).
  The gazelle extension itself ships as **composite files**, not a verbatim `directories`
  copy: `gazelle/{lang.go,BUILD,kinds.go,generate.go}` are section-filtered to the selection
  and the single-language `gazelle/{cpp,rust,java,python,js}.go` generators ride in
  `[features.lint.composite_language_files]` so an omitted language's generator is absent.
  (A `directories` copy would have leaked every `lang:` marker and shipped all generators.)
  The shared `tools/gazelle/{directives,vocab}` vocabulary is depended on by *every*
  generator's gazelle_binary (lint_gen **and** publish_gen), so it ships when lint **OR**
  publish is selected — enumerated identically under both features' `composite_files`
  (resolve_files de-dupes the overlap), and pruned only once both are dropped. `directives.go`
  is marker-gated per feature, hence composite rather than a raw copy.
- The **`remote_cache` feature** owns the BuildBuddy remote-cache wiring: the
  `build:remote-cache` / `build:ci` configs in `.bazelrc`, the API-key block in
  `user.bazelrc.template`, and the README "Remote Cache" section — all wrapped in
  `feature:remote_cache` markers. It owns no files and has no `requires` (caching is
  language-agnostic). The `try-import user.bazelrc` line stays `lang:core` (the template
  still ships its shared-repo-cache / publish blocks regardless).
- The **`host_toolchains` feature** (formerly `custom_toolchains`) owns each language's
  host toolchain wiring beyond the hermetic default — gcc/clang host (C++), host
  interpreter (Python), host JDK (Java), local SDK (Go) — plus the generic
  `remote_cc_toolchain` rule. The `.bazelrc` configs and MODULE-segment registrations are
  wrapped in `feature:host_toolchains` (segments) / `feature:host_toolchains lang:X`
  (`.bazelrc`) markers, and the whole `tools/<lang>/toolchains` dirs ride via
  `[exclude.when_feature_absent].host_toolchains`. `cpp_segment.MODULE.bazel` is a
  composite_language_file so its host register block can be filtered (the `rules_cc` dep
  stays). The cpp and java `tools/<lang>/toolchains/README.md` are its
  composite_language_files, with HTML-comment markers (`<!-- --- BEGIN ... --- -->`) so
  the markers do not render. No `requires` and a no-op for Rust (rules_rust has no local
  toolchain) and for `js` (rules_js always supplies Node.js and pnpm). The hermetic defaults
  (LLVM, rules_python download, `remotejdk_17`, remote Go SDK) always stay.
- The **`vendor_toolchains` feature** owns the Corretto JDKs (local and remote) and the
  starter's `remote_cc_toolchain` instances (xPack GCC `gcc_remote`, LLVM Clang
  `clang_remote`). Its files share the host dirs, so
  `[exclude.when_feature_absent].vendor_toolchains` lists them one by one; its `.bazelrc`
  configs, segment blocks and README sections use `feature:vendor_toolchains` markers.
- A composite file ships only when its language is selected; a `feature:` section inside
  it adds the feature condition. For **always-shipped** files (`.bazelrc`, root `BUILD`)
  that need *both*, use a multi-condition tag (`feature:lint lang:python`). For whole,
  marker-less config files (`.nogo_config.json`, `.pmd.xml`,
  `.spotbugs-exclude.xml`) use `[exclude.when_feature_absent].lint`.
- **`js` merges its dependency manifest.** `package.json` is JSON, which has no
  comments, so it can hold neither section markers nor a user-managed region. npm must
  find a package in the directory of a source file or above it, so the manifest is the
  root `package.json`, as `go.mod` is at the root. It has the starter's tools and the
  repo's own packages, and `bootstrap.npm.merge_package_json` (in `_MERGERS`) merges it on
  a re-bootstrap: the repo's packages and keys stay, and a starter tool gets the higher
  plain version. The starter's own root file also has the packages of the example
  modules. `[npm_starter_packages]` lists the ones that the starter's rules need, and
  `starter_package_json` gives a scaffold only those. A feature adds its own packages
  (`[features.X.npm_packages]`, `manifest.feature_npm_packages`). On a re-bootstrap, such
  a package gets the starter's version, also when the repo's is higher: the `electron`
  package must have the version of the archives in `tools/electron/extensions.bzl`,
  which a re-bootstrap replaces. `pnpm-workspace.yaml` lists the
  starter's package directories. Its user-managed region starts at the tail of that list
  and ends after `allowBuilds`, so it holds the repo's own package directories and pnpm
  settings, and a re-bootstrap can still refresh the starter's entries. The scaffolder
  rewrites the `modules/*` entry for a renamed code dir. `pnpm-lock.yaml` is a `[seed]`.
  `//tools/js:pnpm_lock` loads nothing from `@npm`, so the lock refresh runs when the lock
  is absent or stale. `REPO.bazel` ignores every `node_modules` directory.
- **ESLint is a package of its own.** With `lint` and `js`, `tools/lint/package.json`
  (`[features.lint.language_files].js`, merged like the root one, so a repo's own plugins
  stay) has ESLint and its plugins, and `tools/lint/eslint.config.mjs` (composite, for
  its `//` user-managed region) has the rules. They are not in the root `package.json`,
  because typescript-eslint needs TypeScript 6 under the name `typescript`. In
  `pnpm-workspace.yaml`, the `tools/lint`
  package entry and the `packageExtensions` setting for the formatter of rules_lint have
  `feature:lint` markers. `lint_gen` emits an `eslint_test` for each `ts_check` target,
  whose target is a `js_library` that the ESLint aspect visits. `tools/js/tests` ships
  without `lint`, so its BUILD has `# gazelle:lint_ignore`.
- A **test ships like the code it pins**: if its subject gates helpers behind `lang:`
  markers, the test needs the same markers and its own `composite_files` entry —
  `tools/profile/tests/test_engine.py` mirrors `engine.py`'s per-language bench sections.
  Shipped verbatim it leaves the source repo green and the fork red on a stripped symbol
  (`engine._jmh_args`). `TestProfilingRunnerTestsFilterWithIt` guards the pair.
- `.clang-tidy` / `.clippy.toml` / `ty.toml` are intentionally left ungated (their tools
  come from the toolchain / rules_lint — no dep to gate). `.ruff.toml` ships for the formatter; only
  its `[lint]` block is gated.

## Gazelle-generated lint rules (important)

`lint_test` rules (`ruff_test`, `pmd_test`, …) in BUILD files are emitted by
`bazel run //:lint_gen` (`tools/lint/gazelle`). Comment markers around them are **not**
durable — gazelle rewrites the rules and ignores the comments. To hand-gate such rules
in a shipped file (e.g. `tools/publish/BUILD`), mark the package
`# gazelle:lint_ignore_keep` (freeze: lint_gen neither generates nor prunes there), then
keep the rules wrapped in `feature:lint` markers. Plain `# gazelle:lint_ignore` *prunes*
(deletes) lint rules instead. To regenerate frozen rules: remove the directive, run
lint_gen, re-wrap the emitted rules in `feature:lint`, restore the directive.

The extension also takes a global `-lint_remove` flag (`lang.go` → `removeAll`): it
suppresses generation in every package so `computeEmpty` reaps **all** `lint_test` rules
repo-wide (frozen `lint_ignore_keep` packages excepted). This is the whole-feature
teardown the bootstrap tool runs when `lint` is dropped on re-bootstrap.

## Extending

- **New language**: add `[languages.X]`; add its MODULE.bazel segment + tool dir wrapped
  in `lang:X` markers; add a `[composite_language_files]` entry. If it has a linter, add a
  gazelle generator `tools/lint/gazelle/X.go` and register it under
  `[features.lint.composite_language_files].X` (so it ships only with lint **and** that
  language), plus its `lang:X` block in `gazelle/{BUILD,kinds.go,generate.go}`. Also add its
  formatter to `tools/format/BUILD`, its section and its lock command to
  `templates/README.md`, its file types to `_TEXT_EXTENSIONS`, and, if it has a lock, a
  `_LOCK_REFRESH_COMMANDS` entry and a `[seed]` entry. The CLI screens read the languages
  from the manifest. The tests have tables of the languages that you must extend:
  `LANGUAGES`, `MODULE_SEGMENT_MARKERS` and `FORMAT_PARAM_MARKERS` (`test_scaffolder.py`,
  the 63 subsets), `ALL_LANGUAGES` and `EXPECTED_LABELS` (`test_manifest.py`),
  `EXPECTED_LANGUAGES` (`test_regression.py`) and `_HELLO_CREATORS` (`test_integration.py`).
- **New feature**: add `[features.X]` (+ `requires`); wrap its content in `feature:X`
  markers across composite files; optionally add a `_FEATURE_FINALIZERS` entry.
- **Gate a lint-only config file**: add it to `[exclude.when_feature_absent].lint`.

## `--review`

`confirm` (the `--review` hook) gates each write of a composite file and the README
(`_resolve_managed`) and each plain copy that the manifest lists by name
(`_confirm_copy`: `[core]`, `[languages.X].files`, `[language_files]` and the feature
equivalents). For a merged plain copy (`go.sum`, a `package.json`) it asks when the merge
changes the file. A declined file stays managed, with the repo's content. Directory
copies are not gated: a tool directory is the starter's as a whole.

## Verify

`bazel test //tools/bootstrap/...`, or without Bazel, from `tests/`:
`PYTHONPATH=../src python3 -m unittest test_manifest test_processor test_gomod test_scaffolder test_rebootstrap test_regression`.
Do not run `test_integration.py` as a whole: it is the manual Bazel-in-Bazel suite and
takes hours. Run one case, for example
`PYTHONPATH=../src python3 -m unittest test_integration.TestIntegration.test_js_only`.
After editing Bazel files,
also run `bazel run //:buildifier.fix` and a real `bazel run //tools/bootstrap` smoke
test (scaffold a repo and confirm it builds). The gazelle extension is Go — changes to
`tools/lint/gazelle/*.go` need a `bazel run //:lint_gen` to compile/verify.
