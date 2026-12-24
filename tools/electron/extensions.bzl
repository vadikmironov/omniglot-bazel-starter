"""The Electron release archives, one for each platform.

Renovate's `bazel` manager updates the URLs and hashes below. The `electron` npm
package in the root package.json supplies the type declarations: keep it at the
same version.
"""

load("@bazel_tools//tools/build_defs/repo:http.bzl", "http_archive")

_BUILD_FILE = Label("//tools/electron:electron.BUILD.bazel")

def _electron_impl(module_ctx):
    http_archive(
        name = "electron_linux_x64",
        build_file = _BUILD_FILE,
        sha256 = "d481723fa62485b11f9fb475f8d22b4d5646f39a500d4b4767f105c98140ed97",
        urls = ["https://github.com/electron/electron/releases/download/v45.8.1/electron-v45.8.1-linux-x64.zip"],
    )
    http_archive(
        name = "electron_linux_arm64",
        build_file = _BUILD_FILE,
        sha256 = "45abbcde253e7f48aa174580900b5337a596ad066cb337c2184dad05e16a87e2",
        urls = ["https://github.com/electron/electron/releases/download/v45.8.1/electron-v45.8.1-linux-arm64.zip"],
    )
    http_archive(
        name = "electron_darwin_x64",
        build_file = _BUILD_FILE,
        sha256 = "437f2d5572d70ba33109620f246045075849a2042bc2f3c487cf04adb1f5752f",
        urls = ["https://github.com/electron/electron/releases/download/v45.8.1/electron-v45.8.1-darwin-x64.zip"],
    )
    http_archive(
        name = "electron_darwin_arm64",
        build_file = _BUILD_FILE,
        sha256 = "953b6663354bfe9cc51a2a75eb272d1f661a5c508bb0dab0f00cc94325d595ac",
        urls = ["https://github.com/electron/electron/releases/download/v45.8.1/electron-v45.8.1-darwin-arm64.zip"],
    )
    http_archive(
        name = "electron_win32_x64",
        build_file = _BUILD_FILE,
        sha256 = "79952d052efe63056a11e868b1261585222a2bad42591d92ee90e7c0e10d1178",
        urls = ["https://github.com/electron/electron/releases/download/v45.8.1/electron-v45.8.1-win32-x64.zip"],
    )
    http_archive(
        name = "electron_win32_arm64",
        build_file = _BUILD_FILE,
        sha256 = "88142a20c6212ad9cadaa18210c803b2913c8621b246f4555fcd410ce7a73bdd",
        urls = ["https://github.com/electron/electron/releases/download/v45.8.1/electron-v45.8.1-win32-arm64.zip"],
    )

    # Every archive is pinned by its hash, so MODULE.bazel.lock need not record them.
    return module_ctx.extension_metadata(reproducible = True)

electron = module_extension(implementation = _electron_impl)
