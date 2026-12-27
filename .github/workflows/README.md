# CI workflows

`ci.yml` runs on every PR and push to `main`; `integration.yml` runs weekly;
`renovate.yml` runs the dependency bot every six hours. `release.yml` runs by hand
and makes a draft release (see `tools/publish/README.md`).

## What runs when

| Tier | Jobs | Trigger |
|---|---|---|
| **0** Preflight | `buildifier.check`, `format.check` | PR + push |
| **1** Build & test | Linux x64 (hermetic Clang and GCC, with the glibc check of `//tools/glibc`), macOS ARM64 and x64 (hermetic Clang), Windows x64 and ARM64 (MSVC) | PR + push |
| **1** Lint & coverage | clang-tidy (under Clang and GCC), GCC `-fanalyzer`, PMD/SpotBugs/ruff/ty/ESLint, the gazelle drift gates, the `MODULE.bazel.lock` and `pnpm-lock.yaml` freshness gates, coverage — Linux | PR + push |
| **2** Compilation modes | the same platforms, without macOS x64, under `-c dbg` and `-c opt` | push to `main`, `workflow_dispatch`, or a PR labelled `ci-full-matrix` |
| **3** Weekly | remote toolchains (`gcc_remote`, `clang_remote`, `java_17_remote_corretto_jdk`), RHEL 8 (default toolchain, `gcc_host`, `gcc_remote`, `clang_remote`), the profiling workloads, the bootstrap integration suite | Sundays 03:00 UTC, `workflow_dispatch` |

Preflight is split from the lint job so a formatting slip reports without waiting
on full analysis. The compilation-mode tier is post-merge because the code has
already passed the PR gate, and one run then maps to one squashed commit. Label a
PR `ci-full-matrix` to run tiers 0 to 2 on it.

## Platform scope

One matrix job, `build` in `ci.yml`, covers all platforms and compilation modes.
All platforms build and test `//...`. A target that cannot run on a system says so
in its own `BUILD` file with `target_compatible_with`, and Bazel skips it. On
Windows, these are:

- container images and the coverage report
- `//tools/profile/criterion_pprof` — the profiler uses Unix signals
- `//modules/go_app_with_cgo_dep` — cgo parses GCC-style compiler diagnostics, so
  rules_go does not accept `msvc-cl`

The formatters and `//tools/lint:clang_tidy` are `manual`, because some of them have
no Windows program. The preflight and lint jobs run them.

One exclusion on Windows is by tag, in `bazel_test`: the profiling workloads.
gperftools has no Windows build and memray ships no Windows wheels.

`//tools/cpp/llvm` is not set up for Windows, so C++/Java lint and format are
Linux/macOS only.

The weekly remote-toolchain jobs are scoped per toolchain: the C++ ones cover the
C++ modules, since the remote compilers link against the host glibc, while the
remote JDK covers `//...`.

The weekly RHEL 8 jobs run the tests and the lint tests of `//modules/...` in Red
Hat's UBI 8.10 container. They use no cache: Bazel does not record the host in its
cache keys, so results from Ubuntu could hide a tool that does not run on RHEL 8.

## Other behaviour

- BuildBuddy remote caching speeds up both CI and local builds, each configured
  with its own API key. Fork PRs have no access to the secret and run uncached
- The cache is never a reason for a red build. Every job calls Bazel through
  `.github/scripts/bazel.sh`. It adds the cache when the key is present. When
  Bazel exits with a code it reserves for remote cache or build event failures
  (32, 34, 38, 39, 45), the script runs the command once more without the cache
  and leaves a warning on the run. A build or test failure is never retried
- Stale runs are cancelled when new commits are pushed
- Any job can be triggered manually via `workflow_dispatch`
- The `coverage` job publishes the latest `main` report to GitHub Pages and
  comments coverage on PRs
- A failing weekly run opens or updates a single issue labelled `ci-weekly`; none
  of its jobs gate a merge

## Renovate

`renovate.yml` runs Renovate self-hosted, every six hours and on
`workflow_dispatch`. The hosted Mend app cannot run Bazel, so its PRs leave
`MODULE.bazel.lock`, `go.sum` and `maven_install.json` stale and fail the lock
freshness gate. The self-hosted run executes the repo's own refresh commands as
`postUpgradeTasks` before each commit:

| Manager | Commands |
|---|---|
| `bazel-module`, `bazelisk`, `cargo`, `custom.regex` | `bazel mod deps --lockfile_mode=update` |
| `bazel-module`, `maven_install` artifacts (their own "maven artifacts" group) | `bazel run --repo_env=REPIN=1 --repo_env=ANDROID_HOME= @omniglot-bazel-starter_maven_dependencies//:pin`, then the lock refresh |
| `gomod` | `go mod tidy` with containerbase's Go; Bazel's `@rules_go//go` runner would pull the 2 GB LLVM toolchain, and go_deps is not in the module lock |
| `pep621` | none: Renovate runs `uv lock` itself |
| `npm` | `bazel run --repo_env=ANDROID_HOME= //tools/js:pnpm_lock`, so the pnpm that Bazel pins writes `pnpm-lock.yaml`; an update waits until the release is 7 days old |

The command allowlist lives in `renovate-global.json5`; the tasks live in
`/renovate.json`. A command that is not on the allowlist does not run.

`custom.regex` is the LLVM release in `tools/cpp/llvm_segment.MODULE.bazel`, which
no built-in manager reads. Its pull request lists what follows by hand: the
clang-format hook, and the release of the `llvm` module that the builds need.

### Setup

Do steps 1 to 4 before the workflow lands on `main`: the schedule starts with
the merge, and a run without the secrets fails at the token step.

1. Create a GitHub App (Settings, Developer settings, GitHub Apps) with these
   repository permissions: Commit statuses, Contents, Issues, Pull requests
   and Workflows as read and write; Administration, Checks and Dependabot
   alerts as read. Uncheck "Webhook active".
2. Install the App on this repository.
3. Create an environment named `renovate` (Settings, Environments) and limit
   its deployment branches to `main`. Add two secrets to it: `RENOVATE_APP_ID`
   (the App ID) and `RENOVATE_APP_PRIVATE_KEY` (a private key generated on
   the App page). The job binds to this environment, so only a run from
   `main` can mint the token; `workflow_dispatch` works from `main` only.
4. Remove this repository from the Mend Renovate app installation, and close
   its open `renovate/*` PRs and its Dependency Dashboard issue. Renovate
   matches branches and issues by author, so it treats the old ones as
   user-modified and opens a second dashboard.
5. Run once in dry-run mode and read the log before the schedule takes over:

```bash
gh workflow run renovate.yml -f dry-run=full -f log-level=debug
```

A full dry run still executes the `postUpgradeTasks`, so it validates the
Bazel commands and the tool install; it only skips creating branches and PRs.

The App's commits trigger CI like any other push, which the workflow's own
`GITHUB_TOKEN` would not. The token reaches every task command through
Renovate's git environment, so a compromised dependency that runs code during
`bazel mod deps` could use it: the environment above limits the blast radius
to what a run from `main` can do, and one required approving review on `main`
stops the App from merging its own PRs.
