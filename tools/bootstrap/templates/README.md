# omniglot-bazel-starter

<!-- --- BEGIN user-managed --- -->
_Describe your project here. This section is yours — it is preserved when you
re-run the bootstrap tool, while the rest of this file is refreshed._
<!-- --- END user-managed --- -->

## Project Layout

- `{{code_dir}}/` — your code: modules, services, and apps
- `MODULE.bazel` — module definition, segmented by language for easy pruning.
  Put your own entries in its user-managed region: a re-bootstrap keeps them.
- `tools/` — toolchains, formatters, and per-language dependency configuration

Add a module under `{{code_dir}}/`, then `bazel build //...` and
`bazel test //...` to confirm it wires up. The toolchains are already
configured — no per-language setup required.

## Install Bazelisk

Toolchains are hermetic, so Bazelisk is the only thing you need installed — it
reads `.bazelversion` and fetches the matching Bazel release on demand.

```bash
# Auto: system install (apt/.deb) when root or passwordless sudo is available,
# otherwise a no-sudo install into ~/.local/bin (PATH wired into your shell rc)
tools/setup/install_bazelisk.sh

# Force one mode or the other
tools/setup/install_bazelisk.sh --user      # no sudo, ~/.local/bin
tools/setup/install_bazelisk.sh --system    # apt/.deb, prompts for sudo
```

Linux only. Run `bazel version` to verify (restart your shell first if the
installer added `~/.local/bin` to your PATH).

Downloads go through `tools/setup/download_lib.sh`, which resumes from the bytes
already on disk instead of restarting when a transfer stops making progress.
Behind a slow or stalling proxy, raise `DOWNLOAD_STALL_SECONDS` (default 30, the
seconds under `DOWNLOAD_MIN_SPEED` before an attempt is abandoned) or
`DOWNLOAD_MAX_STALLED_RETRIES` (default 5).

Behind a corporate proxy, put your settings in the user-managed regions of
`.bazeliskrc` (where Bazelisk downloads Bazel from), `bazel_downloader.cfg`
(`rewrite` rules for Bazel's downloads) and `project.bazelrc` (committed Bazel
flags, such as a custom certificate store). A re-bootstrap keeps them.

## Common Commands

```bash
# List runnable targets — apps, buildifier, venv (plain `//...` lists everything)
bazel query 'kind("(py|cc|go|java|rust)_binary|buildifier|_venv", //...)'

# Build / test everything
bazel build //...
bazel test //...                     # excludes lint tests — run lint separately

# Format source (all languages), then Bazel/Starlark files
bazel run //:buildifier.fix
bazel run //:format
```
# --- BEGIN feature:lint ---

Linting is a separate, generated step — per-target `lint_test` rules are emitted
by Gazelle and then run as tests:

```bash
bazel run //:lint_gen                # preview without writing: -- -mode diff
bazel test --test_tag_filters=lint //...
```
# --- END feature:lint ---

### Sync dependencies

After adding or removing a module extension repo in a `*.MODULE.bazel` segment, sync
the `use_repo()` calls.
# --- BEGIN lang:python,java,rust,go,js ---
After editing a language's dependency manifest, refresh its lockfile too.
# --- END lang:python,java,rust,go,js ---
After any of these commands, refresh `MODULE.bazel.lock` as a whole. Each of them
refreshes only the entries of the module extensions that it evaluates.

```bash
bazel mod tidy                                                        # Bazel  — use_repo() calls in the MODULE segments
# --- BEGIN lang:python ---
bazel run //tools/python:lock.update                                  # Python — tools/python/pyproject.toml
# --- END lang:python ---
# --- BEGIN lang:java ---
REPIN=1 bazel run @omniglot-bazel-starter_maven_dependencies//:pin    # Java   — Maven artifacts
# --- END lang:java ---
# --- BEGIN lang:rust ---
CARGO_BAZEL_REPIN=1 bazel fetch @crates//...                          # Rust   — tools/rust/Cargo.toml
# --- END lang:rust ---
# --- BEGIN lang:go ---
bazel run @rules_go//go -- mod tidy                                   # Go     — go.mod / go.sum
# --- END lang:go ---
# --- BEGIN lang:js ---
bazel run //tools/js:pnpm_lock                                        # JS/TS  — package.json files
# --- END lang:js ---
bazel mod deps --lockfile_mode=update                                 # Bazel  — MODULE.bazel.lock as a whole, after any command above
```

## Oldest glibc on Linux

A Linux build fails if a program, or a library that it brings with it, needs a glibc newer
than 2.28. The first releases with glibc 2.28 or later are Debian 10, Fedora 29, RHEL 8, and Ubuntu 18.10
(20.04 for LTS). `tools/glibc` checks the programs of all languages, for x86-64 and ARM64.
To set a different limit, add this line to `project.bazelrc`. An empty value turns the check off.

```
build:linux --//tools/glibc:limit=2.34
```

# --- BEGIN lang:go ---
Go programs are built without cgo. Thus they are static and need no glibc. For a target with cgo, set `pure = "off"`.

# --- END lang:go ---
# --- BEGIN feature:host_toolchains lang:cpp,python,java,go ---
## Other Toolchains

Besides the hermetic defaults, you can select other toolchains with `--config`.
The host toolchains use the compilers, interpreters and SDKs that are installed
on the machine. If one is not installed, the build stops with a message that
tells you what to install. The setup is in `tools/<lang>/toolchains/`.
# --- END feature:host_toolchains lang:cpp,python,java,go ---
# --- BEGIN feature:vendor_toolchains lang:cpp,java ---
The vendor toolchains download a pinned compiler or JDK when you first use them.
# --- END feature:vendor_toolchains lang:cpp,java ---
# --- BEGIN feature:host_toolchains lang:cpp,python,java,go ---

```bash
# --- END feature:host_toolchains lang:cpp,python,java,go ---
# --- BEGIN feature:host_toolchains lang:cpp ---
bazel build --config=gcc_host //...                      # C++ via host GCC
bazel build --config=clang_host //...                    # C++ via host Clang
# --- END feature:host_toolchains lang:cpp ---
# --- BEGIN feature:vendor_toolchains lang:cpp ---
bazel build --config=gcc_remote //...                    # C++ via downloaded pinned xPack GCC
bazel build --config=clang_remote //...                  # C++ via downloaded pinned Clang (hermetic-llvm minimal)
# --- END feature:vendor_toolchains lang:cpp ---
# --- BEGIN feature:host_toolchains lang:python ---
bazel build --config=python_host //...                   # Python via host interpreter (auto-discovered)
# --- END feature:host_toolchains lang:python ---
# --- BEGIN feature:host_toolchains lang:java ---
bazel build --config=java_host //...                     # Java via newest host JDK (auto-discovered)
# --- END feature:host_toolchains lang:java ---
# --- BEGIN feature:vendor_toolchains lang:java ---
bazel build --config=java_17_local_corretto_jdk //...    # Java via local Corretto JDK 17
bazel build --config=java_17_remote_corretto_jdk //...   # Java via downloaded Corretto JDK 17
# --- END feature:vendor_toolchains lang:java ---
# --- BEGIN feature:host_toolchains lang:go ---
bazel build --config=go_host //...                       # Go via newest host SDK (auto-discovered)
# --- END feature:host_toolchains lang:go ---
# --- BEGIN feature:host_toolchains lang:cpp,python,java,go ---
```
# --- END feature:host_toolchains lang:cpp,python,java,go ---

# --- BEGIN feature:remote_cache ---
## Remote Cache (BuildBuddy)

Local builds can share a BuildBuddy remote cache for faster builds:

```bash
# 1. Copy the template and add your API key
cp user.bazelrc.template user.bazelrc
# Edit user.bazelrc — uncomment and set your BuildBuddy API key

# 2. Build with the remote cache enabled
bazel build --config=remote-cache //...
```

`user.bazelrc` is gitignored. See `user.bazelrc.template` for the full list of
flags it documents.
# --- END feature:remote_cache ---
## Local Disk Cache

Faster local builds, shared across every Bazel project you build. Add to your
**user-global `~/.bazelrc`** (not this repo — it applies to all your workspaces):

```bash
build --disk_cache=~/.cache/bazel-disk
build --experimental_disk_cache_gc_max_size=15G   # bounded; auto-GC'd when idle (Bazel 7.4+)
```

The same action-cache (AC/CAS) mechanism as the remote cache, on local disk:
identical actions (e.g. a shared protobuf compile) run once and are reused
everywhere, and `bazel clean` becomes cheap to recover from. Trades disk for
speed — tune the size to taste.
# --- BEGIN feature:coverage ---

## Code Coverage

Coverage works across all languages through `bazel coverage`, merged into one LCOV
report and rendered to HTML by the hermetic lcov `genhtml` (no system `lcov` needed):

```bash
# Collect coverage across the repo (merged LCOV)
bazel coverage --combined_report=lcov //...

# Render the HTML report to ./coverage-html/, then open index.html
bazel run //tools/coverage:report
```
# --- END feature:coverage ---
# --- BEGIN feature:coverage lang:cpp ---

C++ uses LLVM source-based coverage on the default Clang toolchain; add
`--config=gcc_hermetic` to measure the GCC build (gcov) instead.
# --- END feature:coverage lang:cpp ---
# --- BEGIN feature:coverage ---

The `coverage-html/` output is ready to publish to GitHub Pages or a self-hosted
TeamCity instance — wire it into your CI.
# --- END feature:coverage ---
# --- BEGIN feature:profiling ---

## Profiling

CPU and memory profiling driven by tagged benchmark targets, rendered to
flamegraphs by a fully hermetic toolchain (in-process capture → pprof → folded
stacks → inferno SVG — no system tools needed). The contract is
language-independent: targets tagged `profiling-cpu` are framework benches,
targets tagged `profiling-mem` are one-shot memory workload binaries, and the
runner drives either:

```bash
# List profilable targets (tags: profiling-cpu / profiling-mem)
bazel run //tools/profile -- --list

# Profile a target: SVG flamegraph + top-N table into ./profile-out/
bazel run //tools/profile -- //path/to:bench_target

# Real benchmark timings — no profiler attached (CPU benches only)
bazel run //tools/profile -- //path/to:bench_target --measure

# Terminal flamegraph viewer; --all profiles every discovered target
bazel run //tools/profile -- //path/to:bench_target --view

# Sample with the host system profiler instead (non-hermetic; Linux perf,
# CPU benches only; needs kernel.perf_event_paranoid <= 2)
bazel run //tools/profile -- //path/to:bench_target --sampler=perf
```

To make a package profilable, add `# gazelle:profiling` to its BUILD file and
run `bazel run //:profile_gen` — workload sources under `benches/` (CPU) and
`mem/` (one-shot memory) get tagged targets generated, wired to the package's
library, and reaped when sources disappear. Hand-written targets carrying the
tags work equally; packages without the directive are never touched.

Capture is per-language; the rendering spine and the runner are shared:

| Language | CPU bench (`benches/`) | Memory workload (`mem/`) |
|---|---|---|
# --- END feature:profiling ---
# --- BEGIN feature:profiling lang:rust ---
| Rust | criterion benches sampled by pprof-rs, hooked in through criterion's `Profiler` trait by `//tools/profile/criterion_pprof` — a dep on every generated bench target, installed with `Criterion::default().with_profiler(PProfProfiler::new(100))` and writing `profile.pb` into criterion's per-benchmark directory. pprof-rs ships an equivalent behind its own `criterion` feature; keeping the hookup here means that feature's criterion 0.5 dependency doesn't pin your benches. | gperftools `tcmalloc` heap profiler driven over FFI by a `mem/prof_dump.rs` shim, linked via `link_deps = ["@gperftools//:tcmalloc"]` (rules_rust deprecates C++ libraries in `deps`). No `#[global_allocator]` needed — tcmalloc interposes `malloc`/`free` — and every allocation is recorded, so all four buckets are exact. Requires the `cpp` language, since the conversion reuses gperftools and llvm-symbolizer. |
# --- END feature:profiling lang:rust ---
# --- BEGIN feature:profiling lang:go ---
| Go | `testing.B` benches in `benches/bench_*_test.go` (stdlib capture via `-test.cpuprofile`) | `runtime/pprof` heap profile dumped to `$MEMPROF_OUT` after `runtime.GC()`, via a `mem/prof_dump.go` shim; cross-platform |
# --- END feature:profiling lang:go ---
# --- BEGIN feature:profiling lang:cpp ---
| C++ | google/benchmark + gperftools `cpu_profiler`, wrapped in ProfilerStart/Stop by a `benches/prof_main.cpp` entrypoint (`$CPUPROF_OUT`) | gperftools `tcmalloc` heap profiler dumped under a `$MEMPROF_OUT` prefix, via a `mem/prof_dump.cpp` shim; the runner symbolizes the legacy-format dumps with the hermetic pprof + llvm-symbolizer |
# --- END feature:profiling lang:cpp ---
# --- BEGIN feature:profiling lang:python ---
| Python | pytest-benchmark benches run under pyinstrument by a `benches/conftest.py` shim that writes folded stacks to `$CPUPROF_OUT` (profile mode un-pauses pytest-benchmark's instrumentation blanking; timings there are not quotable) | memray tracker via a `mem/prof_dump.py` shim; live-at-exit allocations written as folded stacks (bytes) to `$MEMPROF_OUT` |
# --- END feature:profiling lang:python ---
# --- BEGIN feature:profiling lang:java ---
| Java | JMH benches (`benches/Bench*.java`, annotation-processed) recorded by `-prof jfr`; the runner converts per-bench recordings via the hermetic jfrconv (`--state runnable` — its `--cpu` only matches async-profiler's own recordings) | JFR allocation samples via a `mem/ProfDump.java` shim dumped to `$MEMPROF_OUT`; jfrconv `--alloc --total` renders bytes. Allocation-rate semantics, not live heap |
# --- END feature:profiling lang:java ---
# --- BEGIN feature:profiling ---

Never quote timings from profile runs — use `--measure`; profiling distorts
timing.
# --- END feature:profiling ---
# --- BEGIN lang:js ---

## JavaScript and TypeScript

Bazel supplies Node.js and pnpm, so the machine needs neither. The repository
is a pnpm workspace:

- The root `package.json` has the npm packages: the tools of the starter, and
  the packages that you add. Each one is available as `//:node_modules/<name>`.
  npm must find a package in the directory of a source file or above it, so
  the file is at the root.
- A re-bootstrap merges the file. Your own packages stay, and the tools of the
  starter get the version of the starter, unless yours is higher.
- After a change to it, run `bazel run //tools/js:pnpm_lock`.
- pnpm refuses a package release that is less than 7 days old
  (`minimumReleaseAge` in `pnpm-workspace.yaml`).

`//tools/js:defs.bzl` has the rules: `ts_check` does a type check, and
`js_bundle` makes a bundle for a browser page or for Node.js. `tools/js/tests`
shows them in use. Prettier formats TypeScript, JavaScript, JSON, CSS and HTML,
except the files that `.prettierignore` lists.
# --- END lang:js ---
# --- BEGIN feature:lint lang:js ---

ESLint is the linter. `bazel run //:lint_gen` adds an ESLint test for each
`ts_check` target. The rules are in `tools/lint/eslint.config.mjs`: put your own
configuration objects in its user-managed region. Some rules use the types, so
a problem in the types of a source can also show as an ESLint problem. ESLint
and its plugins are the packages of `tools/lint/package.json`. Add a plugin of
your own there: a re-bootstrap merges that file too.
# --- END feature:lint lang:js ---
# --- BEGIN feature:electron ---

### Electron

`electron_app` from `//tools/electron:defs.bzl` puts bundles into the directory
of an Electron app and adds the targets that start it:

```bash
bazel run //path/to:app                    # Linux, macOS and Windows
bazel run //path/to:app_windows            # WSL: the Windows Electron
```

To make a zip file with Electron and the app, build `app_package` on the system
that the file is for. A computer that runs the app does not need Bazel:

```bash
bazel build --stamp --embed_label=1.2.3 //path/to:app_package
```

The app has the icon of Electron until you set the `icon` attribute. Windows
needs an `.ico` file and macOS a PNG image:

```starlark
icon = select({
    "@platforms//os:macos": "icon.png",
    "//conditions:default": "icon.ico",
}),
```

`tools/electron/tests` has a small app. The Electron program comes from the
archives in `tools/electron/extensions.bzl`. The `electron` npm package in the
root `package.json` supplies only the type declarations, and must have the same
version. Renovate opens a pull request for each: merge the two together. A
re-bootstrap gives the two the version of the starter.
# --- END feature:electron ---
# --- BEGIN lang:python ---

## Pre-commit Hooks

Fast local formatting/linting checks (< 2s, no Bazel startup). The `pre-commit`
binary comes from the project virtual environment:

```bash
# Create .venv with all dev tools including pre-commit
# (run again after a change of the Python version or of the dependencies)
bazel run //tools/python:generate_virtual_env

# Install the git hook (one-time), then it runs on every commit
.venv/bin/pre-commit install

# Run on all files on demand
.venv/bin/pre-commit run --all-files
```

Hooks are configured in `.pre-commit-config.yaml`.
# --- END lang:python ---
# --- BEGIN feature:publish ---

## Publishing

Artifact publishing is orchestrated by `mint`, which resolves versions from git
tags and `.publish.toml` and pushes to Maven, PyPI and generic registries.
# --- END feature:publish ---
# --- BEGIN feature:publish_images ---
It also pushes container images (`--include-pub-targets images`).
# --- END feature:publish_images ---
# --- BEGIN feature:publish ---

```bash
# Publish all modules (dev version)
bazel run //tools/publish:mint -- --mode dev --include-pub-targets all

# Publish a release from a branch
bazel run //tools/publish:mint -- --mode release --branch main --include-pub-targets all

# Print the version plan without building
bazel run //tools/publish:mint -- --mode dev --include-pub-targets all --dry-run
```

`:publish` targets for modules that follow the canonical BUILD convention are
auto-generated — run `bazel run //:publish_gen` after adding modules. See
`tools/publish/README.md` for registry/credential setup.
# --- END feature:publish ---
