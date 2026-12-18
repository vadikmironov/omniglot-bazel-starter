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
        sha256 = "12d485d751fd7b301898d7186704f8826e639d9d246be12edc7f3bb0090e768d",
        urls = ["https://github.com/electron/electron/releases/download/v45.7.0/electron-v45.7.0-linux-x64.zip"],
    )
    http_archive(
        name = "electron_linux_arm64",
        build_file = _BUILD_FILE,
        sha256 = "34f0aa414768e9703a00dc64fcd9e318ed4a65fa182e4ccac5e6b2e86c1121a8",
        urls = ["https://github.com/electron/electron/releases/download/v45.7.0/electron-v45.7.0-linux-arm64.zip"],
    )
    http_archive(
        name = "electron_darwin_x64",
        build_file = _BUILD_FILE,
        sha256 = "1c1610dd4f2176690ad8b89a4db62f1beef155c05db372bd5c5c4493f5bc3091",
        urls = ["https://github.com/electron/electron/releases/download/v45.7.0/electron-v45.7.0-darwin-x64.zip"],
    )
    http_archive(
        name = "electron_darwin_arm64",
        build_file = _BUILD_FILE,
        sha256 = "6ccded869a1211225ae94258a0988429fe02aedbdafd979e09fb91c9445a01b3",
        urls = ["https://github.com/electron/electron/releases/download/v45.7.0/electron-v45.7.0-darwin-arm64.zip"],
    )
    http_archive(
        name = "electron_win32_x64",
        build_file = _BUILD_FILE,
        sha256 = "911cf1d9f6f0af55971f53a3e316b5c22706eaba6c54095f976446932c3cfd82",
        urls = ["https://github.com/electron/electron/releases/download/v45.7.0/electron-v45.7.0-win32-x64.zip"],
    )
    http_archive(
        name = "electron_win32_arm64",
        build_file = _BUILD_FILE,
        sha256 = "b4756526bc623e05e30449d5b514f7bd80e4b0c9179bffd0ef3898d88b6f3c4f",
        urls = ["https://github.com/electron/electron/releases/download/v45.7.0/electron-v45.7.0-win32-arm64.zip"],
    )

    # Every archive is pinned by its hash, so MODULE.bazel.lock need not record them.
    return module_ctx.extension_metadata(reproducible = True)

electron = module_extension(implementation = _electron_impl)
