load("@bazel_skylib//rules:common_settings.bzl", "string_flag")
load("@rules_shell//shell:sh_binary.bzl", "sh_binary")

exports_files(["check.sh"])

# An empty value turns the check off.
string_flag(
    name = "limit",
    build_setting_default = "2.28",
    visibility = ["//visibility:public"],
)

sh_binary(
    name = "check",
    srcs = ["check.sh"],
    visibility = ["//visibility:public"],
)
