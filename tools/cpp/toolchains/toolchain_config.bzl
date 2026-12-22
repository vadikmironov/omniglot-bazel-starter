"""
This toolchain configuration is to demonstrate creation of a toolchain configuration
for a local host compiler. Please see README.md for more information.
"""

load("@bazel_tools//tools/build_defs/cc:action_names.bzl", "ACTION_NAMES")
load("@bazel_tools//tools/cpp:cc_toolchain_config_lib.bzl", "feature", "flag_group", "flag_set", "tool_path")  # buildifier: disable=deprecated-function
load("@rules_cc//cc/common:cc_common.bzl", "cc_common")
load("@rules_cc//cc/toolchains:cc_toolchain_config_info.bzl", "CcToolchainConfigInfo")

# Compiler driver names per family; the binutils share the same bin dir.
_DRIVERS = {
    "clang": struct(c = "clang", cxx = "clang++"),
    "gcc": struct(c = "gcc", cxx = "g++"),
}

all_link_actions = [
    ACTION_NAMES.cpp_link_executable,
    ACTION_NAMES.cpp_link_dynamic_library,
    ACTION_NAMES.cpp_link_nodeps_dynamic_library,
]

all_compile_actions = [
    ACTION_NAMES.preprocess_assemble,
    ACTION_NAMES.linkstamp_compile,
    ACTION_NAMES.c_compile,
    ACTION_NAMES.cpp_compile,
    ACTION_NAMES.cpp_header_parsing,
    ACTION_NAMES.cpp_module_compile,
    ACTION_NAMES.clif_match,
]

all_cxx_compile_actions = [
    ACTION_NAMES.linkstamp_compile,
    ACTION_NAMES.cpp_compile,
    ACTION_NAMES.cpp_header_parsing,
    ACTION_NAMES.cpp_module_compile,
    ACTION_NAMES.clif_match,
]

def _impl(ctx):
    drivers = _DRIVERS[ctx.attr.family]
    tool_path_prefix = ctx.attr.tool_bin_dir
    if not tool_path_prefix:
        fail(("{} needs {} on PATH, and Bazel did not find it. Install it, then run " +
              "`bazel fetch --configure --force`.").format(ctx.label, drivers.cxx))

    # The builtin include dirs are probed from the compiler at fetch time by
    # //tools/cpp/toolchains:host_cc_discovery.bzl (mirroring rules_cc's
    # unix_cc_configure.bzl) and passed in via builtin_include_directories, so
    # the toolchain adapts to whatever gcc/clang version is installed instead
    # of hardcoding version-specific paths.
    builtin_include_directories = ctx.attr.builtin_include_directories

    tool_paths = [
        tool_path(name = "ar", path = tool_path_prefix + "ar"),
        tool_path(name = "compat-ld", path = tool_path_prefix + "ld"),
        tool_path(name = "cpp", path = tool_path_prefix + drivers.cxx),
        tool_path(name = "dwp", path = tool_path_prefix + "dwp"),
        tool_path(name = "gcc", path = tool_path_prefix + drivers.c),
        tool_path(name = "gcov", path = tool_path_prefix + "gcov"),
        tool_path(name = "ld", path = tool_path_prefix + "ld"),
        tool_path(name = "nm", path = tool_path_prefix + "nm"),
        tool_path(name = "objcopy", path = tool_path_prefix + "objcopy"),
        tool_path(name = "objdump", path = tool_path_prefix + "objdump"),
        tool_path(name = "strip", path = tool_path_prefix + "strip"),
    ]

    features = [
        # Bazel only sets the `pic` build variable -- and so only expands the
        # legacy `pic` feature's -fPIC -- when the toolchain says it supports
        # PIC. Without this, shared libraries compile at the compiler's default
        # -fPIE, which GCC resolves with a direct R_X86_64_PC32 against
        # undefined externs and the linker then rejects for a .so.
        feature(name = "supports_pic", enabled = True),
        feature(
            name = "default_linker_flags",
            enabled = True,
            flag_sets = [
                flag_set(
                    actions = all_link_actions,
                    flag_groups = ([
                        flag_group(
                            flags = ctx.attr.link_flags + ctx.attr.link_libs,
                        ),
                    ]),
                ),
            ],
        ),
        # Opt-in support for --features=external_include_paths (set repo-wide in
        # .bazelrc): include external-repo headers via -isystem so their
        # diagnostics don't fail first-party -Werror builds. Hermetic toolchains
        # define this themselves; without it here the flag is silently inert on
        # these toolchains.
        feature(
            name = "external_include_paths",
            flag_sets = [
                flag_set(
                    actions = all_compile_actions,
                    flag_groups = [
                        flag_group(
                            flags = ["-isystem", "%{external_include_paths}"],
                            iterate_over = "external_include_paths",
                            expand_if_available = "external_include_paths",
                        ),
                    ],
                ),
            ],
        ),
    ]
    if ctx.attr.compile_flags:
        features.append(feature(
            name = "default_compile_flags",
            enabled = True,
            flag_sets = [
                flag_set(
                    actions = all_compile_actions,
                    flag_groups = [flag_group(flags = ctx.attr.compile_flags)],
                ),
            ],
        ))
    if ctx.attr.cxx_compile_flags:
        # Not in default_compile_flags: Bazel puts that feature first, and the C++
        # header dirs must come after the include dirs of the external repos.
        features.append(feature(
            name = "default_cxx_compile_flags",
            enabled = True,
            flag_sets = [
                flag_set(
                    actions = all_cxx_compile_actions,
                    flag_groups = [flag_group(flags = ctx.attr.cxx_compile_flags)],
                ),
            ],
        ))

    return cc_common.create_cc_toolchain_config_info(
        ctx = ctx,
        features = features,
        cxx_builtin_include_directories = builtin_include_directories,
        toolchain_identifier = ctx.attr.compiler_flavour_name,
        host_system_name = "local",
        target_system_name = "local",
        target_cpu = ctx.attr.compiler_flavour_name,
        target_libc = "unknown",
        compiler = ctx.attr.compiler_flavour_name,
        abi_version = "local",
        abi_libc_version = "local",
        tool_paths = tool_paths,
    )

cc_toolchain_config = rule(
    implementation = _impl,
    attrs = {
        "builtin_include_directories": attr.string_list(
            doc = "Compiler builtin include search dirs, probed by host_cc_discovery.bzl " +
                  "(or remote_cc_toolchains.bzl). Empty means the compiler was not found " +
                  "at fetch time.",
        ),
        "compile_flags": attr.string_list(
            doc = "Flags added to every compile action, e.g. `--gcc-toolchain=<dir>`.",
        ),
        "compiler_flavour_name": attr.string(
            mandatory = True,
            doc = "A free-form name for the toolchain, used as its identifier, " +
                  "`compiler` and `target_cpu`, e.g. 'gcc_host_local'.",
        ),
        "cxx_compile_flags": attr.string_list(
            doc = "Flags added to every C++ compile action, after the include dirs of the " +
                  "target, but not to C compiles: the result of cxx_include_flags().",
        ),
        "family": attr.string(
            mandatory = True,
            values = _DRIVERS.keys(),
            doc = "Compiler family: selects the driver names (gcc/g++ or clang/clang++).",
        ),
        "link_flags": attr.string_list(
            doc = "Flags added to every link action, before link_libs.",
        ),
        "link_libs": attr.string_list(
            # glibc before 2.34 (RHEL 8) has the thread functions in libpthread.
            default = ["-lstdc++", "-lm", "-lpthread"],
            doc = "Libraries added to every link action, e.g. `-l:libstdc++.a` for a " +
                  "static libstdc++.",
        ),
        "tool_bin_dir": attr.string(
            default = "/usr/bin/",
            doc = "Directory (trailing slash) holding the compiler and binutils, " +
                  "probed from the host by host_cc_discovery. Empty when the " +
                  "compiler is not installed: using the toolchain then fails.",
        ),
    },
    provides = [CcToolchainConfigInfo],
)
