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
        sha256 = "c0970f342bf3d1483195437015f1bb0d319478f6c3d210d538ed21e4222f6a3c",
        urls = ["https://github.com/electron/electron/releases/download/v45.6.1/electron-v45.6.1-linux-x64.zip"],
    )
    http_archive(
        name = "electron_linux_arm64",
        build_file = _BUILD_FILE,
        sha256 = "1943c907c218ad10579a0cab7b2a0e19c4ad3c3c0206f571de58b1cdba536213",
        urls = ["https://github.com/electron/electron/releases/download/v45.6.1/electron-v45.6.1-linux-arm64.zip"],
    )
    http_archive(
        name = "electron_darwin_x64",
        build_file = _BUILD_FILE,
        sha256 = "038b5d278513e9044f99d6848cb6fbe1fdf86665fc6ac620e4f08e8956130352",
        urls = ["https://github.com/electron/electron/releases/download/v45.6.1/electron-v45.6.1-darwin-x64.zip"],
    )
    http_archive(
        name = "electron_darwin_arm64",
        build_file = _BUILD_FILE,
        sha256 = "dc75a922132e76691ab5fbbbd35c57faf0f584752ceb047cdb1cd207b3711eec",
        urls = ["https://github.com/electron/electron/releases/download/v45.6.1/electron-v45.6.1-darwin-arm64.zip"],
    )
    http_archive(
        name = "electron_win32_x64",
        build_file = _BUILD_FILE,
        sha256 = "e7677a96d51a3c6f4eb6b3d9fc68600f50720e31b9d9ce2f5afab1bbe091348d",
        urls = ["https://github.com/electron/electron/releases/download/v45.6.1/electron-v45.6.1-win32-x64.zip"],
    )
    http_archive(
        name = "electron_win32_arm64",
        build_file = _BUILD_FILE,
        sha256 = "f359c6cd94b73532a42a4d2837994ccf52c45afb59b592dac12279f24476edc9",
        urls = ["https://github.com/electron/electron/releases/download/v45.6.1/electron-v45.6.1-win32-arm64.zip"],
    )

    # Every archive is pinned by its hash, so MODULE.bazel.lock need not record them.
    return module_ctx.extension_metadata(reproducible = True)

electron = module_extension(implementation = _electron_impl)
