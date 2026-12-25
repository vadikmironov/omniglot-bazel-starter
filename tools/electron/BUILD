load("@aspect_rules_js//js:defs.bzl", "js_binary")

package(default_visibility = ["//visibility:public"])

exports_files([
    "electron.BUILD.bazel",
    "package_macos.sh",
    "run.cmd",
    "run.sh",
])

config_setting(
    name = "linux_x64",
    constraint_values = [
        "@platforms//os:linux",
        "@platforms//cpu:x86_64",
    ],
)

config_setting(
    name = "linux_arm64",
    constraint_values = [
        "@platforms//os:linux",
        "@platforms//cpu:arm64",
    ],
)

config_setting(
    name = "macos_x64",
    constraint_values = [
        "@platforms//os:macos",
        "@platforms//cpu:x86_64",
    ],
)

config_setting(
    name = "macos_arm64",
    constraint_values = [
        "@platforms//os:macos",
        "@platforms//cpu:arm64",
    ],
)

config_setting(
    name = "windows_x64",
    constraint_values = [
        "@platforms//os:windows",
        "@platforms//cpu:x86_64",
    ],
)

config_setting(
    name = "windows_arm64",
    constraint_values = [
        "@platforms//os:windows",
        "@platforms//cpu:arm64",
    ],
)

js_binary(
    name = "edit_exe",
    data = ["//:node_modules/resedit"],
    entry_point = "edit_exe.mjs",
)

# The tag `manual` on the aliases prevents the download of an archive that no
# app uses when Bazel builds `//...`.
[
    alias(
        name = name,
        actual = select(
            {
                ":linux_arm64": "@electron_linux_arm64//:" + name,
                ":linux_x64": "@electron_linux_x64//:" + name,
                ":macos_arm64": "@electron_darwin_arm64//:" + name,
                ":macos_x64": "@electron_darwin_x64//:" + name,
                ":windows_arm64": "@electron_win32_arm64//:" + name,
                ":windows_x64": "@electron_win32_x64//:" + name,
            },
            no_match_error = "There is no Electron archive for this platform. The archives are in //tools/electron:extensions.bzl.",
        ),
        tags = ["manual"],
    )
    for name in [
        "crash_dll",
        "dist",
        "files",
        "program",
    ]
]

# For a build in WSL. WSL has the CPU type of the Windows machine, so the CPU of
# the build selects the Windows archive.
alias(
    name = "dist_windows",
    actual = select({
        "@platforms//cpu:arm64": "@electron_win32_arm64//:dist",
        "@platforms//cpu:x86_64": "@electron_win32_x64//:dist",
    }),
    tags = ["manual"],
)
