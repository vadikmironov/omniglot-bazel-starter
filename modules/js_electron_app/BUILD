load("//tools/electron:defs.bzl", "electron_app")
load("//tools/js:defs.bzl", "js_bundle", "ts_check")
load("//tools/lint:linters.bzl", "eslint_test")
load("//tools/publish/lang:electron_publish_defs.bzl", "electron_app_publish")

# Without the exclusions, ts_check gets each tsconfig.json two times: from its
# `srcs` and from its `tsconfig` attribute.
_MAIN_SRCS = glob(
    ["main/**"],
    exclude = ["main/tsconfig.json"],
)

_PAGE_SRCS = glob(
    ["page/**"],
    exclude = ["page/tsconfig.json"],
)

_REACT = [
    "//:node_modules/react",
    "//:node_modules/react-dom",
]

# The `electron` package supplies only the type declarations. The Electron
# program comes from //tools/electron.
ts_check(
    name = "main_types",
    srcs = _MAIN_SRCS,
    tsconfig = "main/tsconfig.json",
    deps = ["//:node_modules/electron"],
)

# The type check is in `srcs`, so that a type error stops the bundle. Electron
# supplies the `electron` module when the program runs.
js_bundle(
    name = "main_bundle",
    srcs = _MAIN_SRCS + [":main_types"],
    entry_points = ["main/main.ts"],
    external = ["electron"],
    platform = "node",
)

ts_check(
    name = "page_types",
    srcs = _PAGE_SRCS,
    tsconfig = "page/tsconfig.json",
    deps = _REACT + [
        "//:node_modules/@types/react",
        "//:node_modules/@types/react-dom",
        "//modules/js_lib",
    ],
)

js_bundle(
    name = "page_bundle",
    srcs = _PAGE_SRCS + [":page_types"],
    entry_points = [
        "page/main.tsx",
        "page/index.html",
    ],
    deps = _REACT + ["//modules/js_lib"],
)

electron_app(
    name = "js_electron_app",
    dirs = {
        ":main_bundle": ".",
        ":page_bundle": "page",
    },
    main = "main.cjs",
)

eslint_test(
    name = "main_types.lint",
    size = "small",
    srcs = [":main_types"],
    tags = ["lint"],
)

eslint_test(
    name = "page_types.lint",
    size = "small",
    srcs = [":page_types"],
    tags = ["lint"],
)

electron_app_publish(
    name = "publish",
    artifact_id = "js-electron-app",
    binary_target = ":js_electron_app",
)
