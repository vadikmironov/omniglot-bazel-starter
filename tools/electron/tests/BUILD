load("@aspect_rules_js//js:defs.bzl", "js_test")
load("//tools/electron:defs.bzl", "electron_app")

# No automated test starts this app, because Electron needs a desktop. To check
# Electron on a machine, run `:fixture`, or `:fixture_windows` in WSL. The
# window stays hidden.
electron_app(
    name = "fixture",
    dirs = {
        "fixture/index.html": "page",
        "fixture/main.cjs": ".",
    },
    icon = select({
        "@platforms//os:macos": "fixture/icon.png",
        "//conditions:default": "fixture/icon.ico",
    }),
    main = "main.cjs",
)

js_test(
    name = "app_dir_test",
    size = "small",
    data = [":fixture_dir"],
    entry_point = "app_dir_test.mjs",
)

js_test(
    name = "package_test",
    size = "small",
    args = ["$(rootpath :fixture_package)"],
    data = [":fixture_package"],
    entry_point = "package_test.mjs",
)

js_test(
    name = "exe_test",
    size = "small",
    args = [
        "$(rootpath :fixture_package_exe)",
        "$(rootpath fixture/icon.ico)",
    ],
    data = [
        "fixture/icon.ico",
        ":fixture_package_exe",
        "//:node_modules/resedit",
    ],
    entry_point = "exe_test.mjs",
    target_compatible_with = ["@platforms//os:windows"],
)
