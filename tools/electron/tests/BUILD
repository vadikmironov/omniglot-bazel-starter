load("@rules_shell//shell:sh_test.bzl", "sh_test")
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
    main = "main.cjs",
)

sh_test(
    name = "app_dir_test",
    size = "small",
    srcs = ["app_dir_test.sh"],
    args = ["$(rlocationpath :fixture_dir)"],
    data = [":fixture_dir"],
    deps = ["@rules_shell//shell/runfiles"],
)
