# The LLVM programs that formatting, linting and profiling use: from the llvm
# module on Linux, and from toolchains_llvm on macOS (llvm_segment.MODULE.bazel).

package(default_visibility = ["//:__subpackages__"])

[
    alias(
        name = tool,
        actual = select({
            "@platforms//os:linux": "@llvm//tools:" + tool,
            "@platforms//os:macos": "@llvm_toolchain_llvm//:bin/" + tool,
        }),
        tags = ["manual"],
    )
    for tool in [
        "clang-format",
        "clang-tidy",
        "llvm-symbolizer",
    ]
]
