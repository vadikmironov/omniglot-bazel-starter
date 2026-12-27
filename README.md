# omniglot-bazel-starter

> A bzlmod-based Bazel polyglot monorepo starter — speaks Python, Rust, C++, Java, Go, and JavaScript/TypeScript out of the box.

An opinionated template for teams standing up a new Bazel monorepo and immediately hitting the question *"…but how do we do this in every language at once?"*. Fork it, prune the languages you don't need, and keep the patterns that stayed.

## What's included

- **Hermetic toolchains** for every language, with swappable variants (GCC/Clang, Corretto 17/21/25, Python 3.13, …)
- **Cross-language interop** — working examples of C++ extensions embedded in Python, and Python runtimes bootstrapped from C++
- **Unified lint / format** pipeline via [`aspect_rules_lint`](https://github.com/aspect-build/rules_lint) — ruff, ty, clippy, clang-tidy, clang-format, PMD, spotbugs, ESLint, rustfmt, gofumpt, Prettier, buildifier
- **Cross-language profiling** — CPU + memory flamegraphs from tagged bench targets through a hermetic capture → pprof → [inferno](https://github.com/jonhoo/inferno) pipeline, with a Gazelle extension generating the workload targets and an opt-in host-`perf` sampler
- **Publishing infrastructure** — a Gazelle extension auto-generates `:publish` targets for Maven / PyPI / generic registries (Artifactory, Nexus, Gitea) and GitHub releases
- **Cross-platform CI** — Linux, macOS arm64, Windows — with [BuildBuddy](https://www.buildbuddy.io/) remote caching
- **`bzlmod`-first** — `MODULE.bazel` is segmented by language for easy pruning
- **One-command bootstrap** — scaffold a brand-new repo with only the languages and features you pick via an interactive [`bazel run //tools/bootstrap`](#bootstrapping-a-new-repo)

## Repo shape at a glance

Each supported language follows the same three-part pattern so you see *patterns*, not one-offs:

- `modules/<lang>_app` — a minimal app
- `modules/<lang>_lib` — a library with tests
- `modules/<lang>_app_with_ext_dep` — the same app pulling an external dependency

JavaScript and TypeScript have two modules: `modules/js_lib` and `modules/js_electron_app`.

One hop from any *"how do I do X in `<lang>`?"* question to a working example. The per-language sections below go deeper on each ruleset, toolchain story, external-dependency management, lint pipeline, and interop examples — read the one you care about.

## Bootstrapping a new repo

This repository is itself the template. The bootstrap tool copies a *filtered* slice of it into a new directory — only the languages and features you pick — rewrites the module name throughout, and `git init`s the result.

```bash
# Interactive — prompts for every choice
bazel run //tools/bootstrap

# Review mode — show a diff and confirm before overwriting any file that
# differs from the starter, and inspect each path before pruning on re-bootstrap
bazel run //tools/bootstrap -- --review
```

It walks you through:

- **Target directory** and **repository name** — the module name is rewritten everywhere
- **Languages** — any subset of Python, Rust, C++, Java, Go, JavaScript/TypeScript
- **Optional features** — `lint` (the full static-analysis pipeline), `remote caching`, `publish`, `publish_images` (container images for `publish`), `publish_github` (a release workflow for GitHub), `electron`, `host_toolchains` (the compilers, interpreters and SDKs of the machine) and `vendor_toolchains` (Amazon Corretto JDKs, downloaded GCC and Clang); each auto-adds the languages or features it requires
- **Code directory** — the top-level dir that holds your modules/services/apps

After scaffolding it can refresh dependency lock files and run per-feature finalizers (`lint_gen`, `publish_gen`), then formats the generated Bazel files. The summary prints your `cd` / `bazel build //...` next steps.

**Re-bootstrapping:** point the tool at an already-bootstrapped repo and it detects the existing selection (from the `.omniglot_bootstrap.toml` marker it writes), refreshes the starter baseline, and lets you add or drop languages/features. Dropped owners are pruned (with confirmation), while edits you made inside user-managed regions are carried forward.

Full guide — every prompt, re-bootstrap, and `--review` — in [`tools/bootstrap/README.md`](tools/bootstrap/README.md); manifest format and extension internals in [`tools/bootstrap/AGENTS.md`](tools/bootstrap/AGENTS.md).

## Python

[rules_python](https://github.com/bazelbuild/rules_python/blob/main/README.md) documentation is available [here](https://rules-python.readthedocs.io/en/latest/index.html). Full integration with pip is supported and this repo provides an example of a binary with external dependencies [here](modules/python_app_with_ext_dep/README.md). Monorepo wide pip based repository available in any module, but it is also possible to register several different set of requirements (requirements_dev for example).

Dependencies are declared in [`tools/python/pyproject.toml`](tools/python/pyproject.toml) and resolved into a universal `uv.lock` by [uv](https://docs.astral.sh/uv/), which [rules_python](https://github.com/bazelbuild/rules_python/blob/main/README.md) bundles as a toolchain: the [`lock` rule](https://rules-python.readthedocs.io/en/latest/pypi/lock.html) runs `uv lock` inside Bazel and `pip.parse(uv_lock = ...)` reads the result directly, so one lockfile covers every platform. The uv integration is still tracked as experimental upstream in [rules_python#1975](https://github.com/bazel-contrib/rules_python/issues/1975). [rules_python](https://github.com/bazelbuild/rules_python/blob/main/README.md) does not export a development virtual environment, so [`tools/python/venv.bzl`](tools/python/venv.bzl) adds a small rule that runs `uv sync` with the same uv binary and the hermetic interpreter.

[rules_python](https://github.com/bazelbuild/rules_python/blob/main/README.md) in general allow flexible [toolchain configuration](https://rules-python.readthedocs.io/en/latest/toolchains.html#). It is also possible to use a locally installed python toolchain and this is documented [here](https://rules-python.readthedocs.io/en/latest/toolchains.html#local-toolchain). The [local toolchain definition](tools/python/python_segment.MODULE.bazel) can be selected via `.bazelrc` build flags and [Bazel --config command line option](https://bazel.build/run/bazelrc#config) similar to [C++](#cc). **Note:** [rules_python](https://github.com/bazelbuild/rules_python/blob/main/README.md) are using pre-built Python toolchains [hosted here](https://github.com/astral-sh/python-build-standalone/releases) and automatically map a toolchain version argument to a [specific Python toolchain version](https://github.com/bazelbuild/rules_python/blob/main/python/versions.bzl).

[rules_python](https://github.com/bazelbuild/rules_python/blob/main/README.md) do not provide any development tools like formatting and linting out of the box. This repository makes use of [aspect_rules_lint](https://github.com/aspect-build/rules_lint/blob/main/README.md) in order to provide consistent [formatting](https://github.com/aspect-build/rules_lint/blob/main/docs/formatting.md) and [linting](https://github.com/aspect-build/rules_lint/blob/main/docs/linting.md) experience. Static type checking with Mypy is also supported via standalone [rules_mypy](https://github.com/theoremlp/rules_mypy) which provide a seamless integration with python Bazel targets.

[Python C extension modules](https://docs.python.org/3/extending/extending.html) are supported via `cc_shared_library` combined with `py_library`, using facilities added under [this rules_python C extension support request](https://github.com/bazel-contrib/rules_python/issues/824). This repository includes an [example extension module](modules/cpp_py_ext_module/README.md) that wraps a C++ library for Python consumption. Alternatively, there is a [pybind11 rules](https://github.com/pybind/pybind11_bazel) implementation for Bazel which adds dedicated `pybind_extension`/`pybind_library` rules.

## Rust

[rules_rust](https://github.com/bazelbuild/rules_rust/blob/main/README.md) provides an all-in-one development experience for Bazel enabled monorepos. Official documentation is available [here](https://bazelbuild.github.io/rules_rust/rules.html), but [Rust Project Primer](https://rustprojectprimer.com/build-system/bazel.html) provides a good overview + set of links to Bazel and Rust resources. [This blog post nicely summarizes](https://mmapped.blog/posts/17-scaling-rust-builds-with-bazel) why Bazel as a build tool was a good choice for Rust based ecosystem.

When configuring rules_rust, you need to specify a Rust toolchain version. The full list of available versions can be found [here](https://releases.rs/#rust-versions). [rust_register_toolchains](https://bazelbuild.github.io/rules_rust/#specifying-rust-version) provides a flexibility to define both stable and nightly versions should one wish to use nightly in CI settings.

Rust examples showcase rust binary and library builds, as well as a [binary with crate dependency](modules/rust_app_with_ext_dep/README.md). These examples are based on an adapted version of [rules_rust examples](https://github.com/bazelbuild/rules_rust/tree/main/examples).

[rules_rust](https://github.com/bazelbuild/rules_rust/blob/main/README.md) also provides rustfmt (formatting), clippy (linting), and rustdoc (documentation) rules. `rustfmt` is integrated via [aspect_rules_lint](https://github.com/aspect-build/rules_lint/blob/main/README.md) for consistent formatting usage, while for linting `clippy` is supported via [aspect_rules_lint](https://github.com/aspect-build/rules_lint/blob/main/examples/rust/tools/lint/linters.bzl) with an option to have it standalone via [rules_rust](https://bazelbuild.github.io/rules_rust/rust_clippy.html).

Unlike [rules_python](https://github.com/bazelbuild/rules_python/blob/main/README.md), [rules_rust](https://github.com/bazelbuild/rules_rust/blob/main/README.md) does not allow to use locally installed Rust toolchain yet. This has been [reported in the rules_rust issue tracker](https://github.com/bazelbuild/rules_rust/issues/2275), but there is no activity yet. This issue may in particular affect setups where building local toolchain is not possible or not feasible due to a combination of available compilers and OS.

### Rust <> C++ Interop

There are three main approaches to Rust/C++ interop, each with different trade-offs. [CXX](https://cxx.rs/) is the industry standard for safe bidirectional interop — it uses a `#[cxx::bridge]` macro to define the FFI boundary and generates both C++ headers and Rust glue with zero-cost abstractions. Types like `String`, `Vec`, `UniquePtr`, and `Box` cross the boundary idiomatically, and no `unsafe` code is required on either side. CXX is [production-proven at Chromium scale](https://google.github.io/comprehensive-rust/chromium/interoperability-with-cpp/using-cxx-in-chromium.html) and available on [BCR](https://registry.bazel.build/modules/cxx.rs) as `bazel_dep(name = "cxx.rs")`. Bazel integration requires a custom `rust_cxx_bridge` rule to run the code generator — the [CXX repository](https://github.com/dtolnay/cxx) provides a reference implementation.

For consuming existing C/C++ headers from Rust, [bindgen](https://rust-lang.github.io/rust-bindgen/) auto-generates Rust FFI bindings from header files. [rules_rust](https://github.com/bazelbuild/rules_rust/blob/main/README.md) provides a dedicated [`rust_bindgen_library`](https://bazelbuild.github.io/rules_rust/rust_bindgen.html) rule that wraps the generation and produces a ready-to-use `rust_library`. This works well for large or frequently-changing C APIs but produces `unsafe` bindings and has limited C++ support (no templates or classes). For the reverse direction — exposing a Rust library to C++ — [`rust_static_library`](https://bazelbuild.github.io/rules_rust/rust.html) produces a static archive with `CcInfo`, so any `cc_binary` can depend on it directly. Header generation can be done via [cbindgen](https://github.com/mozilla/cbindgen) (no official Bazel rule yet, [tracked here](https://github.com/bazelbuild/rules_rust/issues/381)) or through CXX bridge definitions. Working BUILD examples for both directions are available in [rules_rust/examples/ffi](https://github.com/bazelbuild/rules_rust/tree/main/examples/ffi).

One gotcha to watch for: C++ static libraries need `-fPIC` when linking with Rust PIE executables, which may require `build --copt -fPIC` in `.bazelrc` or per-target `copts`. When using CXX, the `cxxbridge-cmd` tool version must exactly match the `cxx` crate version — pin both via lockfiles.

### Rust <> Python Interop

[PyO3](https://pyo3.rs/main/index.html) and [rules_pyo3](https://github.com/abrisco/rules_pyo3) provide Rust/Python interop with Bazel integration.

## C/C++

[rules_cc](https://github.com/bazelbuild/rules_cc/blob/main/README.md) are Bazel native implementation of C and C++ build rules in Starlark. Documentation is available [here](https://bazel.build/reference/be/overview#language-specific-native-rules), but in comparison with other rules documentation is very frugal to say the least. Worth noting that according to the [Bazel roadmap](https://bazel.build/about/roadmap#migration-android), rules_cc are expected to get a lot of attention in 2025 to complete the migration to the native Starlark implementation.

Unlike [Python](#python) and [Rust](#rust) there is no clear majority with regards to an external dependency/package management solution. Bazel C++ has several ways to manage third-party dependencies. [The README.md in corresponding C++ example](modules/cpp_app_with_ext_dep/README.md) explores a Bazel-native option based on [Bazel Central Registry (BCR)](https://registry.bazel.build/), but also provides further overview over other potential ways.

C++ support for toolchains is very robust with rich [platforms](https://bazel.build/extending/platforms) and [toolchains](https://bazel.build/extending/toolchains) framework. A hermetic LLVM toolchain is enabled by default for any C++ targets in this repository: [hermetic-llvm](https://github.com/hermeticbuild/hermetic-llvm), on Linux and macOS. The C++, Rust and cgo programs that it builds run on glibc 2.28 (RHEL 8) and later, and on macOS 14 and later. A second [hermetic GCC toolchain](https://github.com/f0rmiga/gcc-toolchain) (pinned GCC 15.2.0) is wired in as an opt-in alternative, selected with `--config=gcc_hermetic` (see [`.bazelrc`](.bazelrc)). Also there is an example of non-hermetic system toolchains which is further documented [here](tools/cpp/toolchains/README.md). Toolchain resolution is documented [here](https://bazel.build/extending/toolchains#toolchain-resolution) and for this repository there are [examples of configuration sets](.bazelrc) which are documented [here](https://bazel.build/run/bazelrc#config) in details.

[aspect_rules_lint](https://github.com/aspect-build/rules_lint/blob/main/README.md) is setup with [clang-format based C++ formatting](https://clang.llvm.org/docs/ClangFormat.html) and [clang-tidy based C++ linting](https://clang.llvm.org/extra/clang-tidy/). Both come from the same hermetic LLVM as the default toolchain ([tools/cpp/llvm](tools/cpp/llvm/BUILD)). clang-tidy is build-toolchain-independent (it parses sources with its own Clang frontend, and under GCC finds its own built-in headers before GCC's — see [tools/lint/README.md](tools/lint/README.md#c-clang-tidy)), so it lints regardless of the selected compiler; the GCC-side analog is GCC's built-in [`-fanalyzer`](https://gcc.gnu.org/onlinedocs/gcc/Static-Analyzer-Options.html), wired as `--config=gcc_analyzer` (scoped to first-party sources, `-Werror`-gated).

## Java

[rules_java](https://github.com/bazelbuild/rules_java/blob/main/README.md) provides Java build rules for Bazel. Documentation is available [here](https://bazel.build/reference/be/java), though like C++ rules, it can be sparse in places. The rules are well-maintained and receive regular updates as part of Bazel's core language support.

External dependencies are managed via [rules_jvm_external](https://github.com/bazel-contrib/rules_jvm_external), which provides Maven artifact resolution and lockfile support. Dependencies are declared in a central `maven.install()` block and referenced using the `@maven//:group_id_artifact_id` pattern. After adding or updating dependencies in `java_segment.MODULE.bazel`, regenerate the lockfile with `REPIN=1 bazel run @omniglot-bazel-starter_maven_dependencies//:pin`. This repo includes examples of [a simple Java binary](modules/java_app/BUILD) and [a binary with Maven dependencies](modules/java_app_with_ext_dep/BUILD) including Log4j and jsoup.

[rules_java](https://github.com/bazelbuild/rules_java/blob/main/README.md) provides flexible [toolchain configuration](https://github.com/bazelbuild/rules_java/blob/main/docs/toolchains.md) with remote Azul Zulu JDKs available by default. This repository also includes custom [Amazon Corretto toolchain configurations](tools/java/toolchains/README.md) demonstrating both remote (auto-downloaded) and local (pre-installed) JDK setups. Toolchain selection is controlled via `--java_runtime_version` and `--java_language_version` flags, with convenience configs available in [.bazelrc](.bazelrc) (e.g., `--config=java_17_remote_corretto_jdk`).

[aspect_rules_lint](https://github.com/aspect-build/rules_lint/blob/main/README.md) is configured with [PMD](https://pmd.github.io/) for linting and [SpotBugs](https://spotbugs.github.io/) for static analysis. Formatting uses [clang-format](https://clang.llvm.org/docs/ClangFormat.html) instead of the default google-java-format, which has [notoriously limited configuration options](https://jqno.nl/post/2024/08/24/why-are-there-no-decent-code-formatters-for-java/).

For unit testing, this repository provides custom macros for JUnit 5 (Jupiter) support in [tools/java/testing](tools/java/testing). The `java_junit5_test` macro wraps `java_test` to run tests via the JUnit Platform ConsoleLauncher, automatically including all required JUnit 5 dependencies. The `java_test_suite` macro creates individual test targets for each source file, enabling better parallelization on RBE, and aggregates them into a test suite. Both macros are derived from [rules_jvm](https://github.com/bazel-contrib/rules_jvm). See [java_lib](modules/java_lib/BUILD) for a usage example.

## Go

[rules_go](https://github.com/bazel-contrib/rules_go/blob/master/README.rst) provides Go build rules for Bazel. Comprehensive documentation is available [here](https://github.com/bazel-contrib/rules_go/blob/master/docs/go/core/rules.md), with detailed toolchain documentation [here](https://github.com/bazel-contrib/rules_go/blob/master/go/toolchains.rst). [Gazelle](https://github.com/bazel-contrib/bazel-gazelle) is used for Go module dependency management via its `go_deps` extension.

External dependencies are managed via `go.mod` and Gazelle's `go_deps` extension. To add or update dependencies, use the wrapped Go command: `bazel run @rules_go//go -- get github.com/package@version`. This updates `go.mod`, `go.sum`, and runs `bazel mod tidy` automatically. Dependencies are then available via their repository names (e.g., `@com_github_stretchr_testify//assert`). See [go_segment.MODULE.bazel](tools/go/go_segment.MODULE.bazel) for dependency configuration details.

[rules_go](https://github.com/bazel-contrib/rules_go/blob/master/README.rst) provides flexible toolchain configuration with remote SDK downloads available by default. This repository also includes a custom [local Go SDK module extension](tools/go/toolchains/local_go_sdk.bzl) for using a pre-installed Go SDK. See [go_segment.MODULE.bazel](tools/go/go_segment.MODULE.bazel) for an example of both local and remote toolchain configuration, with convenience configs available in [.bazelrc](.bazelrc).

[aspect_rules_lint](https://github.com/aspect-build/rules_lint/blob/main/README.md) is configured with [gofumpt](https://github.com/mvdan/gofumpt) for formatting (a stricter superset of gofmt). Static analysis is provided via [nogo](https://github.com/bazel-contrib/rules_go/blob/master/go/nogo.rst), which integrates Go's built-in vet tool and custom analyzers directly into the build process, catching issues at compile time rather than as a separate lint step.

## JavaScript and TypeScript

[rules_js](https://github.com/aspect-build/rules_js) supplies Node.js and [pnpm](https://pnpm.io/), so the machine needs neither. [rules_esbuild](https://github.com/aspect-build/rules_esbuild) supplies the bundler. The rules in [`tools/js/defs.bzl`](tools/js/defs.bzl) use them:

- `ts_check` does a type check of TypeScript sources with `tsc`. A type error fails the build. Its target is a library of the sources, and `bazel run //:lint_gen` adds an ESLint test for it.
- `js_bundle` makes a bundle of TypeScript, TSX, JavaScript and CSS with esbuild, for a browser page or for Node.js.

The npm packages are in the root [`package.json`](package.json): the tools of the starter (TypeScript and Prettier) and the packages of the example modules. Each package is available as `//:node_modules/<name>`. npm must find a package in the directory of a source file or above it, so the file is at the root, as `go.mod` is. In a repository that the bootstrap tool made, the file has only the tools at first. You add your own packages to it, and a re-bootstrap merges the file and keeps them. One [`pnpm-lock.yaml`](pnpm-lock.yaml) locks all the packages. After a change to a `package.json`, run `bazel run //tools/js:pnpm_lock`. pnpm refuses a package release that is less than 7 days old (`minimumReleaseAge` in `pnpm-workspace.yaml`).

[`modules/js_lib`](modules/js_lib/BUILD) is a TypeScript library with a test. Node.js removes the types when it loads the test file, so the test needs no bundle. [`tools/js/tests`](tools/js/tests/BUILD) shows `js_bundle` with React.

[aspect_rules_lint](https://github.com/aspect-build/rules_lint/blob/main/README.md) is configured with [Prettier](https://prettier.io/) as the formatter for TypeScript, JavaScript, JSON, CSS and HTML. [`.prettierignore`](.prettierignore) lists the files that Prettier does not format.

[ESLint](https://eslint.org/) is the linter, with the recommended rules of ESLint, of [typescript-eslint](https://typescript-eslint.io/) (with type information) and of the React hooks plugin. [`tools/lint/eslint.config.mjs`](tools/lint/eslint.config.mjs) has the rules, and [`tools/lint/package.json`](tools/lint/package.json) has ESLint and its plugins. They are in a package of their own because typescript-eslint needs TypeScript 6 under the name `typescript`, and the root `package.json` has TypeScript 7 there. See [tools/lint/README.md](tools/lint/README.md#typescript-eslint).

### Electron

The `electron_app` rule in [`tools/electron/defs.bzl`](tools/electron/defs.bzl) puts bundles into the directory of an [Electron](https://www.electronjs.org/) app and adds the targets that start it. The Electron program comes from the release archives in [`extensions.bzl`](tools/electron/extensions.bzl), one for each platform, and Bazel downloads only the archive that a build uses. [`modules/js_electron_app`](modules/js_electron_app/README.md) is an app with a React page. The page uses a function from `modules/js_lib`.

The target `<name>_package` makes a zip file with Electron and the app, for a computer without Bazel. [rules_pkg](https://github.com/bazelbuild/rules_pkg) makes the file on Linux and Windows. On macOS, [`package_macos.sh`](tools/electron/package_macos.sh) uses the tools of the system, because the app needs a signature. The attribute `icon` gives the package an icon. On Windows, the icon, the name and the version must be in the program file, and [`edit_exe.mjs`](tools/electron/edit_exe.mjs) writes them with [resedit](https://github.com/jet2jet/resedit-js). Build the target on the system that the file is for. The flags `--stamp --embed_label=1.2.3` set the version of the app.

The rule supports Linux, macOS and Windows. In WSL, the target `<name>_windows` starts the app in the Windows Electron. Renovate updates the archives in a pull request of their own: merge it together with the update of the `electron` npm package.

## Developer Setup

### Install Bazelisk

Bazelisk is the only Bazel binary you need — it reads `.bazelversion` and fetches the matching Bazel release on demand. The installer verifies each download's SHA256 and chooses an install mode automatically:

```bash
# Auto: system install (apt/.deb) when root or passwordless sudo is available,
# otherwise a no-sudo install into ~/.local/bin
tools/setup/install_bazelisk.sh

# Force a no-sudo user install (~/.local/bin, PATH wired into your shell rc)
tools/setup/install_bazelisk.sh --user

# Force a system-wide install (apt/.deb; prompts for sudo if needed)
tools/setup/install_bazelisk.sh --system
```

The installer script is Linux-only; on macOS use `brew install bazelisk`, on Windows `choco install bazelisk` (or `npm install -g @bazel/bazelisk` on any platform). Run `bazel version` to verify (restart your shell first if the installer added `~/.local/bin` to your PATH). Pin a specific launcher version with `BAZELISK_VERSION=v1.25.0`.

#### Behind a corporate proxy

Three committed files have a user-managed region for proxy settings, and a re-bootstrap keeps what you put there:

- `.bazeliskrc`: where Bazelisk downloads Bazel itself from (`BAZELISK_BASE_URL`).
- `bazel_downloader.cfg`: `rewrite` rules that send Bazel's downloads through a caching proxy (Artifactory or similar).
- `project.bazelrc`: committed Bazel flags, for example a custom certificate store behind a TLS-inspecting proxy.

### Common Commands

```bash
# List runnable targets — apps, buildifier, venv (plain `//...` lists everything)
bazel query 'kind("(py|cc|go|java|rust)_binary|buildifier|_venv", //...)'

# Build / test everything
bazel build //...
bazel test //...                     # excludes lint tests — run lint separately

# Format source (all languages), then Bazel/Starlark files
bazel run //:buildifier.fix
bazel run //:format

# Lint: (re)generate per-target lint rules, then run them as tests
bazel run //:lint_gen                # preview without writing: -- -mode diff
bazel test --test_tag_filters=lint //...

# Regenerate dependency locks after editing a manifest
bazel run //tools/python:lock.update                                  # Python — tools/python/pyproject.toml
REPIN=1 bazel run @omniglot-bazel-starter_maven_dependencies//:pin    # Java   — Maven artifacts
CARGO_BAZEL_REPIN=1 bazel fetch @crates//...                          # Rust   — tools/rust/Cargo.toml
bazel run @rules_go//go -- mod tidy                                   # Go     — go.mod / go.sum
bazel run //tools/js:pnpm_lock                                        # JS/TS  — package.json files
bazel mod tidy                                                        # Bazel  — use_repo() calls in the MODULE segments
bazel mod deps --lockfile_mode=update                                 # Bazel  — MODULE.bazel.lock as a whole, after any command above
```

### Oldest glibc on Linux

A Linux build fails if a program, or a library that it brings with it, needs a glibc newer
than 2.28. The first releases with glibc 2.28 or later are Debian 10, Fedora 29, RHEL 8, and Ubuntu 18.10
(20.04 for LTS). [`tools/glibc`](tools/glibc/defs.bzl) checks the programs of all languages, for x86-64 and ARM64.
To set a different limit, add this line to `project.bazelrc`. An empty value turns the check off.

```
build:linux --//tools/glibc:limit=2.34
```

Go programs are built without cgo. Thus they are static and need no glibc. For a target with cgo, set `pure = "off"`.

### Dependency Updates

[Renovate](https://docs.renovatebot.com/) watches every manifest — `bazel_dep` versions in the MODULE segments, `tools/rust/Cargo.toml`, `go.mod`, the Maven artifact list, the `package.json` files, `tools/python/pyproject.toml` (refreshed as a whole `uv.lock` via lock-file maintenance, since the names there are unpinned), the `oci.pull` image digests, and the LLVM release in `tools/cpp/llvm_segment.MODULE.bazel` — and opens a PR per update. It runs self-hosted from [`.github/workflows/renovate.yml`](.github/workflows/renovate.yml), which regenerates `MODULE.bazel.lock`, `go.sum`, `maven_install.json` and `pnpm-lock.yaml` before each commit (setup in [`.github/workflows/README.md`](.github/workflows/README.md)). CI validates each one like any other change; merge when green. To try one locally first:

```bash
gh pr checkout <number>       # e.g. gh pr checkout 49
bazel test //...              # or just the affected module's tests
```

For a manual bump (or to take over a Renovate PR that needs extra work):

```bash
git switch -c build/<dep>-<version> main

# 1. Edit the version where it lives:
#    Bazel modules — bazel_dep(...) in the tools/<lang>/*.MODULE.bazel segments
#    Rust          — tools/rust/Cargo.toml           Python — tools/python/pyproject.toml
#    Go            — bazel run @rules_go//go -- get <module>@<version>
#    Java          — artifacts in tools/java/java_segment.MODULE.bazel
#    JS/TS         — the root package.json
#    OCI images    — oci.pull digests in tools/publish/publish_segment.MODULE.bazel
# 2. Regenerate the matching lock ("Regenerate dependency locks" above)

bazel test //...
bazel test --test_tag_filters=lint //...

git add -A && git commit -m "Bump <dep> to <version>"
git push -u origin build/<dep>-<version>
gh pr create --base main --fill
```

**Distroless image PRs carry no changelog by nature**: the images are digest pins on floating tags (`:nonroot`) that upstream rebuilds continuously without versioned releases, so there is no release to link a digest to. Renovate instead injects a note and the upstream commit-history link into those PR bodies (configured in `renovate.json`); review them by checking the [distroless commit log](https://github.com/GoogleContainerTools/distroless/commits/main) and letting CI exercise the images.

### Remote Cache (BuildBuddy)

Local builds can use a BuildBuddy remote cache for faster builds (bring your own API key):

```bash
# 1. Copy the template and add your API key
cp user.bazelrc.template user.bazelrc
# Edit user.bazelrc — uncomment and set your BuildBuddy API key

# 2. Build with remote cache enabled
bazel build --config=remote-cache //modules/...
bazel test --config=remote-cache //modules/...
```

The `user.bazelrc` file is gitignored. See `user.bazelrc.template` for details.

### Local Disk Cache

For faster local builds that also carry across all your Bazel projects, add a shared on-disk action cache to your **user-global `~/.bazelrc`** (not this repo — it applies to every workspace you build):

```bash
build --disk_cache=~/.cache/bazel-disk
build --experimental_disk_cache_gc_max_size=15G   # bounded; auto-GC'd when idle (Bazel 7.4+)
```

Same action-cache (AC/CAS) mechanism as the BuildBuddy remote cache, kept on local disk: identical actions — e.g. compiling a shared dependency like protobuf — run once and are restored across every project, and a `bazel clean` becomes cheap to recover from (mostly cache hits, not a full rebuild). It trades disk for speed, so tune the size to taste. Unlike the remote-cache config above, it lives in `~/.bazelrc` rather than the per-repo `user.bazelrc`, so one setting covers all your repos.

### Pre-commit Hooks

Fast local formatting and linting checks (< 2s, no Bazel startup):

```bash
# Create .venv with all dev tools including pre-commit
# (run again after a change of the Python version or of the dependencies)
bazel run //tools/python:generate_virtual_env

# Install hooks (one-time)
.venv/bin/pre-commit install

# Hooks run automatically on git commit
# Run manually on all files:
.venv/bin/pre-commit run --all-files
```

**Hooks configured:** buildifier (Bazel files), ruff (Python), clang-format (Java/C++).

### CI Workflow

Tiered across preflight, the per-PR build/test/lint gate, post-merge `-c dbg`/`-c opt` runs and a weekly schedule — see [.github/workflows/README.md](.github/workflows/README.md).

### Code Coverage

Coverage works across all languages through `bazel coverage`, merged into a single LCOV report and rendered to HTML by the hermetic lcov `genhtml` (no system `lcov` needed):

```bash
# 1. Collect coverage across the repo (merged LCOV)
bazel coverage --combined_report=lcov //...

# 2. Render the HTML report to ./coverage-html/, then open index.html
bazel run //tools/coverage:report
```

- **C++** uses LLVM source-based coverage on the default Clang toolchain; add `--config=gcc_hermetic` to measure the GCC build (gcov) instead.
- In CI, the `coverage` job publishes the latest `main` report to **GitHub Pages** and posts the overall line coverage on pull requests, along with the delta against the current `main` baseline. Enable Pages with source **"GitHub Actions"** (Settings → Pages).

**TeamCity (optional self-hosted sink):** the same LCOV / `genhtml` output feeds a private TeamCity instance (the free self-hosted Professional edition):

1. Run `bazel coverage --combined_report=lcov //...` then `bazel run //tools/coverage:report` as a build step.
2. Publish `coverage-html/` as a build artifact and add a **report tab** with start page `index.html`.
3. Emit the coverage statistic so TeamCity tracks the trend and can gate on a threshold: `##teamcity[buildStatisticValue key='CodeCoverageL' value='<pct>']`.
4. Add the **Commit Status Publisher** build feature to post the coverage build status back to the GitHub PR.

### Profiling

CPU and memory profiling driven by tagged benchmark targets, rendered to flamegraphs by a fully hermetic toolchain (in-process capture → pprof → folded stacks → inferno SVG — no system tools needed). The contract is language-independent: targets tagged `profiling-cpu` are framework benches, targets tagged `profiling-mem` are one-shot memory workload binaries, and the runner drives either. Example workloads live in `modules/{rust,go,cpp,python,java}_workloads`:

```bash
# List profilable targets (tags: profiling-cpu / profiling-mem)
bazel run //tools/profile -- --list

# Profile a CPU bench: SVG flamegraph + top-N table per bench function
bazel run //tools/profile -- //modules/{rust|go|cpp|python|java}_workloads:bench_matmul

# Profile a one-shot memory workload (heap profile at dump time)
bazel run //tools/profile -- //modules/{rust|go|cpp|python|java}_workloads:mem_retained_growth

# Real benchmark timings — no profiler attached
bazel run //tools/profile -- //modules/{rust|go|cpp|python|java}_workloads:bench_matmul --measure

# Browse the captured stacks in the terminal (flamelens TUI)
bazel run //tools/profile -- //modules/{rust|go|cpp|python|java}_workloads:bench_matmul --view

# Sample with the host system profiler instead (non-hermetic; Linux perf)
bazel run //tools/profile -- //modules/{rust|go|cpp|python|java}_workloads:bench_matmul --sampler=perf
```

Artifacts land in `profile-out/<package>/<target>/{cpu|mem}/` as self-contained `.svg` flamegraphs (click-to-zoom, Ctrl-F search — open in any browser), `.folded` stacks, and `top.txt` summaries. `--all` profiles every discovered target; `--size N` rescales a workload (exported as `WORKLOAD_N`); `--profile-seconds S` adjusts capture length.

To profile your own code, add `# gazelle:profiling` to the package's BUILD file and run `bazel run //:profile_gen`: workload sources under `benches/` (CPU) and `mem/` (memory) get their tagged targets generated, wired to the package's library, and reaped when sources disappear. Hand-written targets carrying the tags work equally; the generator never touches packages without the directive.

Capture is per-language; everything downstream (folded stacks, rendering, the runner) is shared:

| Language | CPU bench (`benches/`) | Memory workload (`mem/`) |
|---|---|---|
| Rust | [criterion](https://github.com/criterion-rs/criterion.rs) benches sampled by [pprof-rs](https://github.com/tikv/pprof-rs), hooked in through criterion's `Profiler` trait by `//tools/profile/criterion_pprof` — a dep on every generated bench target, installed with `Criterion::default().with_profiler(PProfProfiler::new(100))` and writing `profile.pb` into criterion's per-benchmark directory. pprof-rs ships an equivalent behind its own `criterion` feature; keeping the hookup here means that feature's criterion 0.5 dependency doesn't pin your benches. | gperftools `tcmalloc` heap profiler, driven over FFI by `modules/rust_workloads/mem/prof_dump.rs` — the same mechanism C++ uses. Linking it is the whole integration: tcmalloc interposes `malloc`/`free`, so Rust's allocations are captured without a `#[global_allocator]`. It records every allocation rather than sampling, so all four buckets are exact and directly comparable with C++. Its predecessor, `jemalloc_pprof`, could report only live bytes — jemalloc removed `opt.prof_accum` in 5.0.0, putting cumulative counts permanently out of reach. Because the capture rides the C++ shard, Rust memory profiling requires the `cpp` language; Rust CPU profiling does not. |
| Go | `testing.B` benches in `benches/bench_*_test.go` (stdlib capture via `-test.cpuprofile`) | `runtime/pprof` heap profile dumped to `$MEMPROF_OUT` after `runtime.GC()` (shim: `modules/go_workloads/mem/prof_dump.go`). Cross-platform; records the GC-managed live heap by sampled allocation site, and uniquely carries *both* the cumulative and live views in one artifact. Sampled every 32 KiB (`runtime.MemProfileRate`, matching Rust's `lg_prof_sample`); the runtime scales values back up, so each run prints its effective sample count and error bar. A workload must hold its result across the dump (`runtime.KeepAlive`) or the dump's own GC collects it. |
| C++ | [google/benchmark](https://github.com/google/benchmark) benches + the [gperftools](https://github.com/gperftools/gperftools) CPU profiler, wrapped in `ProfilerStart`/`ProfilerStop` by a shared entrypoint (`benches/prof_main.cpp`, output to `$CPUPROF_OUT`) | gperftools `tcmalloc` heap profiler dumped under a `$MEMPROF_OUT` prefix (shim: `modules/cpp_workloads/mem/prof_dump.cpp`); tracks every live allocation from `HeapProfilerStart` on, so the binary links tcmalloc as its allocator. Both captures write gperftools' legacy profile format — the runner symbolizes it against the bench binary with the hermetic pprof + the toolchain's own `llvm-symbolizer`, then rejoins the shared pipeline. |
| Python | [pytest-benchmark](https://pytest-benchmark.readthedocs.io/) benches sampled by [pyinstrument](https://pyinstrument.readthedocs.io/): a shared `benches/conftest.py` runs the session under the sampler and renders its frame tree as folded stacks to `$CPUPROF_OUT` directly (no pprof hop). In profile mode the shim also un-pauses pytest-benchmark's instrumentation blanking — it blanks `sys` profile hooks around every timed section, so an unpatched run would sample everything *except* the benchmarks. | [memray](https://bloomberg.github.io/memray/) tracker via `mem/prof_dump.py`: allocations still live when tracking stops are written as folded stacks (honest bytes) to `$MEMPROF_OUT`, alongside one file per bucket. memray records **every** allocation rather than sampling, so Python reports all four buckets exactly — cumulative and live, bytes and counts. Note the bytes include CPython object overhead, so they exceed the logical payload a workload prints. Linux/macOS only (memray upstream). |
| Java | [JMH](https://github.com/openjdk/jmh) benches (annotation processor wired as a `java_plugin`; sources `benches/Bench*.java` map to `bench_*` targets) recorded per-bench by `-prof jfr`; the runner converts recordings with the hermetic [jfrconv](https://github.com/async-profiler/async-profiler) — passing `--state runnable`, since its `--cpu` flag only matches async-profiler's own recordings, not JDK-JFR ones. | JFR weighted allocation samples (`jdk.ObjectAllocationSample`) via `mem/ProfDump.java`, dumped to `$MEMPROF_OUT` and rendered by jfrconv `--alloc --total` (bytes). Note the semantics: allocation *rate* attributed by site, not a live-heap snapshot. JFR *can* profile live objects — `jdk.OldObjectSample`, rendered by `jfrconv --live` — but the shim does not enable it yet; those are leak-sampler semantics (a bounded queue of objects surviving a GC), not byte-accurate heap accounting. |

- **Profile runs are not measurement runs.** Quote timings only from `--measure` runs; profiling distorts them.
- **`--sampler=perf` uses the host `perf`** (not Bazel-provided): install your distribution's linux-tools package and ensure `kernel.perf_event_paranoid` ≤ 2. Unlike in-process capture it sees kernel/syscall frames, and `perf stat`/hardware counters explain what flamegraphs can't (e.g. the matmul loop-order gap is `LLC-load-misses`, the pointer-chase gap is stalled cycles). One recording covers the whole bench binary and renders as `<target>-perf.svg` next to the per-function in-process SVGs. On WSL2, sampling works via software clock but hardware PMU counters are typically unavailable.

## Publishing

Artifact publishing is managed by `mint`, a publish orchestrator that handles version resolution via git tags and `.publish.toml`. Supports Artifactory, Nexus, and Gitea registries, and GitHub releases.

```bash
# Publish all modules (dev version)
bazel run //tools/publish:mint -- --mode dev

# Publish a release
bazel run //tools/publish:mint -- --mode release --branch main

# Publish a single component set
bazel run //tools/publish:mint -- --mode dev --scope java_all

# Dry run (print version plan without building)
bazel run //tools/publish:mint -- --mode dev --dry-run

# Direct invocation (advanced — requires PUBLISH_VERSION)
PUBLISH_VERSION=1.2.3 bazel run --config=publish //modules/java_lib:publish
```

Configuration is via `.publish.toml` (version schemas, component grouping), `.bazelrc` flags (registry URL), and `~/.netrc` credentials. See [tools/publish/README.md](tools/publish/README.md) for full setup.

`:publish` targets for modules that follow the canonical BUILD convention (rule name matches package basename) are auto-generated by a Gazelle extension — run `bazel run //:publish_gen` to (re)emit them. CI enforces convergence via `-publish_strict`. See [Auto-Generating `:publish` Targets](tools/publish/README.md#auto-generating-publish-targets-gazelle) for details.

## Contributing
Contributions and feedback are welcome! Feel free to open a pull request for any suggestions or improvements.

## Roadmap

- Rust ⇄ C/C++ interop example with working BUILD targets
- Python extension module written in Rust (PyO3)
- Possible additions: `rules_kotlin`, `rules_dotnet`

## License

Released under the MIT License — see [LICENSE](LICENSE).
