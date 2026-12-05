load("@aspect_rules_js//js:defs.bzl", "js_library")
load("@rules_shell//shell:sh_binary.bzl", "sh_binary")

package(default_visibility = ["//visibility:public"])

config_setting(
    name = "optimized",
    values = {"compilation_mode": "opt"},
)

config_setting(
    name = "windows_arm64",
    constraint_values = [
        "@platforms//os:windows",
        "@platforms//cpu:arm64",
    ],
)

js_library(
    name = "tsconfig_base",
    srcs = ["tsconfig.base.json"],
)

# This package loads nothing from `@npm`, so this target also runs when
# pnpm-lock.yaml is absent or out of date.
sh_binary(
    name = "pnpm_lock",
    srcs = ["pnpm_lock.sh"],
    args = ["$(rootpath @pnpm//:pnpm)"],
    data = ["@pnpm"],
)
