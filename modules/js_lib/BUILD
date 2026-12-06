load("//tools/lint:linters.bzl", "eslint_test")

# The publish feature has no rule for a JavaScript package.
# gazelle:publish_ignore

load("@aspect_rules_js//js:defs.bzl", "js_library", "js_test")
load("@npm//:defs.bzl", "npm_link_all_packages")
load("//tools/js:defs.bzl", "ts_check")

package(default_visibility = ["//visibility:public"])

npm_link_all_packages(name = "node_modules")

js_library(
    name = "js_lib",
    srcs = glob(["src/**/*.ts"]),
)

ts_check(
    name = "js_lib_types",
    srcs = glob([
        "src/**/*.ts",
        "tests/**/*.ts",
    ]),
    deps = [":node_modules/@types/node"],
)

js_test(
    name = "js_lib_test",
    size = "small",
    # The type check is an input, so a type error stops the test. From
    # package.json, Node.js learns that the files are ES modules.
    data = [
        "package.json",
        ":js_lib",
        ":js_lib_types",
    ],
    entry_point = "tests/test_hello_world_lib.ts",
)

eslint_test(
    name = "js_lib_types.lint",
    size = "small",
    srcs = [":js_lib_types"],
    tags = ["lint"],
)
