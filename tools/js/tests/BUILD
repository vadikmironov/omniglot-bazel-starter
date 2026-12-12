# This directory ships without the `lint` feature, so `lint_gen` must add no
# lint test here.
# gazelle:lint_ignore

load("@aspect_rules_js//js:defs.bzl", "js_test")
load("@bazel_skylib//rules:copy_file.bzl", "copy_file")
load("@bazel_skylib//rules:write_file.bzl", "write_file")
load("@npm//:defs.bzl", "npm_link_all_packages")
load("//tools/js:defs.bzl", "js_bundle", "ts_check")

npm_link_all_packages(name = "node_modules")

js_test(
    name = "node_smoke_test",
    size = "small",
    entry_point = "node_smoke_test.mjs",
)

_FIXTURE_SRCS = glob(["fixture/**"])

_REACT = [
    ":node_modules/react",
    ":node_modules/react-dom",
]

_REACT_TYPES = [
    ":node_modules/@types/react",
    ":node_modules/@types/react-dom",
]

ts_check(
    name = "fixture_types",
    srcs = _FIXTURE_SRCS,
    deps = _REACT + _REACT_TYPES,
)

js_bundle(
    name = "fixture_node",
    srcs = _FIXTURE_SRCS,
    entry_points = ["fixture/render.tsx"],
    platform = "node",
    deps = _REACT,
)

js_bundle(
    name = "fixture_page",
    srcs = _FIXTURE_SRCS,
    entry_points = [
        "fixture/page.tsx",
        "fixture/index.html",
    ],
    deps = _REACT,
)

# For the import of "./value", esbuild prefers `value.ts` to `value.js`. This
# `value.ts` is in the output tree, but it is not an input of the bundle. Thus
# the bundle must contain `value.js`.
write_file(
    name = "undeclared_value",
    out = "undeclared/value.ts",
    content = ['export const value = "undeclared";'],
)

# As an input of the bundle, this target makes sure that `value.ts` is in the
# output tree before esbuild runs.
copy_file(
    name = "undeclared_marker",
    src = ":undeclared_value",
    out = "undeclared_marker.txt",
)

js_bundle(
    name = "undeclared_bundle",
    srcs = [
        "undeclared/entry.js",
        "undeclared/value.js",
        ":undeclared_marker",
    ],
    entry_points = ["undeclared/entry.js"],
    platform = "node",
)

js_test(
    name = "bundle_test",
    size = "small",
    data = [
        ":fixture_node",
        ":fixture_page",
        ":fixture_types",
        ":undeclared_bundle",
    ],
    entry_point = "bundle_test.mjs",
)
