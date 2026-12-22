# The LLVM programs that formatting, linting and profiling use, from the llvm
# module (llvm_segment.MODULE.bazel).

package(default_visibility = ["//:__subpackages__"])

[
    alias(
        name = tool,
        actual = "@llvm//tools:" + tool,
        tags = ["manual"],
    )
    for tool in [
        "clang-format",
        "clang-tidy",
        "llvm-symbolizer",
    ]
]
