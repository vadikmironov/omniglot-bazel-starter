# C++ Toolchains

This directory contains non-hermetic C++ toolchain configurations that use system-installed GCC or Clang compilers. These complement the default [toolchains_llvm](https://github.com/bazel-contrib/toolchains_llvm) hermetic toolchain and demonstrate how to configure custom C++ toolchains in Bazel.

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
- `link_libs`: libraries for each link action. The default is `["-lstdc++", "-lm"]`. Use
  `-l:libstdc++.a` when the libstdc++ of the compiler is newer than the libstdc++ of the
  host.

In `copts`, `linkopts` and `link_libs`, `{repo}` is the root directory of the repo, and
`{archive:<name>}` is the directory of an extra archive.

One instance is for one host CPU: its toolchain uses the CPU of the host that downloads it.
For a different CPU, declare one more instance with the archive for that CPU.

Both vendors have fully hermetic upgrades worth adopting later: the
[`llvm` BCR module](https://registry.bazel.build/modules/llvm) (hermetic-llvm's zero-sysroot
cc_toolchain, ~50x smaller than the toolchains_llvm distribution) is a viable replacement for
toolchains_llvm once upstream `bazel coverage` support lands
([#675](https://github.com/hermeticbuild/hermetic-llvm/issues/675)), and xPack GCC could be
hardened the same way by pairing it with a minimal downloaded sysroot.

## Auto-discovery

No compiler version or include path is pinned here: `host_cc_discovery.bzl` probes the
installed `g++`/`clang++` at fetch time for their builtin include search directories and
tool location (mirroring rules_cc's `unix_cc_configure.bzl`), and `toolchain_config.bzl`
consumes the probed values. After upgrading a host compiler, refresh with
`bazel fetch --configure --force`. The same convention backs the host Python and Java toolchains
(`tools/python/toolchains/host_python_discovery.bzl`, `tools/java/toolchains/host_jdk_discovery.bzl`).

## Hermetic toolchains (the production defaults)

The configs above are **non-hermetic examples** — they rely on whatever `gcc`/`clang` is
installed on the host. For reproducible builds the repo ships two hermetic toolchains, wired
as core C++ dependencies (not gated behind the `host_toolchains` feature, so they survive a
bootstrap that drops this directory):

- **Hermetic LLVM/Clang** ([toolchains_llvm](https://github.com/bazel-contrib/toolchains_llvm)) —
  the default; no flag needed.
- **Hermetic GCC** ([gcc-toolchain](https://github.com/f0rmiga/gcc-toolchain), pinned GCC 15.2.0) —
  opt in with `--config=gcc_hermetic` (or `--config=gcc_hermetic_debug` for resolution debugging).
