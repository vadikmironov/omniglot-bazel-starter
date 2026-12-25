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
        sha256 = "fac4e412c83c71d4fe78c098aba46486db84e76e7511bce28dfe914ee2c737a3",
        urls = ["https://github.com/electron/electron/releases/download/v45.8.2/electron-v45.8.2-linux-x64.zip"],
    )
    http_archive(
        name = "electron_linux_arm64",
        build_file = _BUILD_FILE,
        sha256 = "95495383472fad0dd0ad369db46ec53b59ec74b47ce44efc3f67011b8b31eecc",
        urls = ["https://github.com/electron/electron/releases/download/v45.8.2/electron-v45.8.2-linux-arm64.zip"],
    )
    http_archive(
        name = "electron_darwin_x64",
        build_file = _BUILD_FILE,
        sha256 = "5f24b6b10fdc4c40ca1ff4927cc4f7f29a3743f63230a4970d10c282f5b8ab2f",
        urls = ["https://github.com/electron/electron/releases/download/v45.8.2/electron-v45.8.2-darwin-x64.zip"],
    )
    http_archive(
        name = "electron_darwin_arm64",
        build_file = _BUILD_FILE,
        sha256 = "4b70082b29acbb746d1a0d4f20290ca7f988f2c07a29a2082b2b3b88bac79b1e",
        urls = ["https://github.com/electron/electron/releases/download/v45.8.2/electron-v45.8.2-darwin-arm64.zip"],
    )
    http_archive(
        name = "electron_win32_x64",
        build_file = _BUILD_FILE,
        sha256 = "995589212d0daceb6e37e828dcc565765c343aba9bf2b7acbc4f912c8b1be3b3",
        urls = ["https://github.com/electron/electron/releases/download/v45.8.2/electron-v45.8.2-win32-x64.zip"],
    )
    http_archive(
        name = "electron_win32_arm64",
        build_file = _BUILD_FILE,
        sha256 = "5d12016a128e277d8f765daccd6102ceae349f526b6f77879fb7b75fe8a55e94",
        urls = ["https://github.com/electron/electron/releases/download/v45.8.2/electron-v45.8.2-win32-arm64.zip"],
    )

    # Every archive is pinned by its hash, so MODULE.bazel.lock need not record them.
    return module_ctx.extension_metadata(reproducible = True)

electron = module_extension(implementation = _electron_impl)
