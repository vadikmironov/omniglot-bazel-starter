# C++ Toolchains

This directory contains non-hermetic C++ toolchain configurations that use system-installed GCC or Clang compilers. These complement the default hermetic LLVM toolchain and demonstrate how to configure custom C++ toolchains in Bazel.

Based on the [Bazel C++ Toolchain Tutorial](https://bazel.build/tutorials/ccp-toolchain-config) and the [rules_cc minimal example](https://github.com/bazelbuild/rules_cc/blob/main/examples/custom_toolchain/toolchain_config.bzl).

## Quick Start

These toolchains use compilers already installed on your system (`gcc`/`g++` or `clang`/`clang++`). If the compiler is not installed, the build stops with a message that names it.

```bash
# Build with system GCC
bazel build --config=gcc_host //modules/cpp_app

# Build with system Clang
bazel build --config=clang_host //modules/cpp_app

# Debug toolchain resolution
bazel build --config=gcc_host_debug //modules/cpp_app
```

## Available .bazelrc Configurations

```bash
--config=gcc_host        # Use system GCC (non-hermetic)
--config=clang_host      # Use system Clang (non-hermetic)
--config=gcc_host_debug  # GCC with toolchain resolution debugging
```
<!-- --- BEGIN feature:vendor_toolchains --- -->

The remote pinned compilers below add two configurations:

```bash
--config=gcc_remote      # Downloaded pinned xPack GCC (non-hermetic linking)
--config=clang_remote    # Downloaded pinned hermetic-llvm minimal Clang (non-hermetic linking)
```
<!-- --- END feature:vendor_toolchains --- -->

## Remote pinned compilers

`remote_cc_toolchains.bzl` defines the repository rule `remote_cc_toolchain`. One instance
downloads a pinned compiler archive with SHA256 verification on first use of its `--config`,
and connects it through the same `toolchain_config.bzl` as the host compilers. The archives
have no libc or sysroot, so the compiler compiles and links against the host glibc: pinned
compiler, host runtime. Use it when the distro compiler is too old, or when downloads must
come through an artifact proxy.
<!-- --- BEGIN feature:vendor_toolchains --- -->

The starter declares two instances in `tools/cpp/cpp_segment.MODULE.bazel`, both for Linux
x86_64:

| Instance | Config | Compiler |
|---|---|---|
| `remote_xpack_gcc` | `gcc_remote` | [xPack GCC](https://github.com/xpack-dev-tools/gcc-xpack) 15.2.0, links libstdc++ statically |
| `remote_llvm_clang` | `clang_remote` | [hermetic-llvm](https://github.com/hermeticbuild/hermetic-llvm) "minimal" Clang 23.1.2 (~38 MB, also has clang-tidy, clang-format and llvm-cov) |
<!-- --- END feature:vendor_toolchains --- -->

### Add your own compiler

You do not edit the starter files for this.

1. Declare an instance in a segment of your own, for example
   `tools/cpp/my_compilers.MODULE.bazel`. This example is a Clang 20 archive that uses the
   libstdc++ of a second archive, GCC 13:

   ```starlark
   remote_cc_toolchain = use_repo_rule("//tools/cpp/toolchains:remote_cc_toolchains.bzl", "remote_cc_toolchain")

   remote_cc_toolchain(
       name = "clang20",
       family = "clang",
       urls = ["https://artifacts.example.com/clang-20.1.8-linux-x64.tar.xz"],
       sha256 = "<sha256 of the Clang archive>",
       extra_archives = {
           "gcc13": [
               "url=https://artifacts.example.com/gcc-13.3.0-linux-x64.tar.xz",
               "sha256=<sha256 of the GCC archive>",
           ],
       },
       copts = ["--gcc-toolchain={archive:gcc13}"],
       linkopts = ["--gcc-toolchain={archive:gcc13}"],
   )
   ```

2. Include the segment in the user-managed region at the end of the root `MODULE.bazel`.
   A re-bootstrap keeps this region:

   ```starlark
   # --- BEGIN user-managed ---
   include("//tools/cpp:my_compilers.MODULE.bazel")
   # --- END user-managed ---
   ```

3. Add a config to `project.bazelrc` (committed; `.bazelrc` reads it):

   ```
   build:clang20 --platforms=//tools/cpp/toolchains:x86_64_linux_platform
   build:clang20 --extra_toolchains=@clang20//:all
   ```

4. Build with the config: `bazel build --config=clang20 //modules/cpp_app`.

The attributes of `remote_cc_toolchain`:

- `urls`, `sha256` and `strip_prefix`: the compiler archive. After `strip_prefix`, its `bin/`
  must contain the drivers (`gcc` and `g++`, or `clang` and `clang++`) and the binutils.
- `family`: `gcc` or `clang`.
- `symlinks`: more names in `bin/` for tools that the archive has under a different name,
  for example `{"ld": "ld.lld", "ar": "llvm-ar"}`.
- `extra_archives`: more archives, each extracted into its own sub directory of the repo:
  `{name: ["url=...", "sha256=...", "strip_prefix=..."]}`. `url=` can occur more than one
  time (mirrors). `strip_prefix=` is optional.
- `copts`: flags for each compile action. The rule also gives these flags to the compiler
  when it probes the builtin include directories, so that the probe finds the same headers
  as the build.
- `linkopts`: flags for each link action.
- `link_libs`: libraries for each link action. The default is
  `["-lstdc++", "-lm", "-lpthread"]`. Use `-l:libstdc++.a` when the libstdc++ of the compiler
  is newer than the libstdc++ of the host. Keep `-lpthread` in your own list: glibc before
  2.34 (RHEL 8) has the thread functions in a separate library.

The downloads work the same as `http_archive`: they use the login in `~/.netrc` (or in the file
that the `NETRC` environment variable names) and the URL rewrites in `bazel_downloader.cfg`.

In `copts`, `linkopts` and `link_libs`, `{repo}` is the root directory of the repo, and
`{archive:<name>}` is the directory of an extra archive.

One instance is for one host CPU: its toolchain uses the CPU of the host that downloads it.
For a different CPU, declare one more instance with the archive for that CPU.

These compilers link against the glibc of the host. For programs that must run on an older
glibc, use the default toolchain on Linux or `--config=gcc_hermetic`: both target glibc 2.28.
The check of `//tools/glibc` is off for the compilers here.

## Auto-discovery

No compiler version or include path is pinned here: `host_cc_discovery.bzl` probes the
installed `g++`/`clang++` at fetch time for their builtin include search directories and
tool location (mirroring rules_cc's `unix_cc_configure.bzl`), and `toolchain_config.bzl`
consumes the probed values. After upgrading a host compiler, refresh with
`bazel fetch --configure --force`. The same convention backs the host Python and Java toolchains
(`tools/python/toolchains/host_python_discovery.bzl`, `tools/java/toolchains/host_jdk_discovery.bzl`).

The probe also gives the directories of the C++ standard library headers. The host and
remote toolchains add them to each C++ compile as `-nostdinc++ -isystem<dir>`. The compiler
finds the same headers in the same order without these flags, but clang-tidy does not: it
gets only the flags of the toolchain, and it finds only a GCC in a standard location, such as
`/usr` or `/opt/rh`. For a GCC in a different location, clang-tidy without these flags uses
the headers of the system GCC. On RHEL 8 that is GCC 8, which has no `<span>` or `<ranges>`.

## Hermetic toolchains (the production defaults)

The configs above are **non-hermetic examples** — they rely on whatever `gcc`/`clang` is
installed on the host. For reproducible builds the repo ships two hermetic toolchains, wired
as core C++ dependencies (not gated behind the `host_toolchains` feature, so they survive a
bootstrap that drops this directory):

- **Hermetic LLVM/Clang** ([hermetic-llvm](https://github.com/hermeticbuild/hermetic-llvm), on Linux
  and macOS) — the default; no flag needed.
- **Hermetic GCC** ([gcc-toolchain](https://github.com/f0rmiga/gcc-toolchain), pinned GCC 15.2.0) —
  opt in with `--config=gcc_hermetic` (or `--config=gcc_hermetic_debug` for resolution debugging).
