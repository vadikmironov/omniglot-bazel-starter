load("@rules_shell//shell:sh_test.bzl", "sh_test")

sh_test(
    name = "check_test",
    size = "small",
    srcs = ["check_test.sh"],
    data = [
        "//tools/glibc:check.sh",
        "@bazel_tools//tools/zip:zipper",
    ],
    env = {
        "CHECK": "$(rootpath //tools/glibc:check.sh)",
        "ZIPPER": "$(rootpath @bazel_tools//tools/zip:zipper)",
    },
    target_compatible_with = ["@platforms//os:linux"],
)
