#!/usr/bin/env bash

# The launcher of the electron_app rule (defs.bzl).
# Arguments: the runfiles path of the `version` file of an Electron archive,
# the runfiles path of the app directory, then the arguments for the app.

# --- begin runfiles.bash initialization v3 ---
# Copy-pasted from the Bazel Bash runfiles library v3.
set -uo pipefail
set +e
f=bazel_tools/tools/bash/runfiles/runfiles.bash
# shellcheck disable=SC1090
source "${RUNFILES_DIR:-/dev/null}/$f" 2>/dev/null ||
    source "$(grep -sm1 "^$f " "${RUNFILES_MANIFEST_FILE:-/dev/null}" | cut -f2- -d' ')" 2>/dev/null ||
    source "$0.runfiles/$f" 2>/dev/null ||
    source "$(grep -sm1 "^$f " "$0.runfiles_manifest" | cut -f2- -d' ')" 2>/dev/null ||
    source "$(grep -sm1 "^$f " "$0.exe.runfiles_manifest" | cut -f2- -d' ')" 2>/dev/null ||
    {
        echo >&2 "ERROR: cannot find $f"
        exit 1
    }
f=
set -e
# --- end runfiles.bash initialization v3 ---

die() {
    echo >&2 "electron: $*"
    exit 1
}

# Only `bazel run` passes the two arguments that the target supplies.
[[ $# -ge 2 ]] || die "start this program with 'bazel run'"
version_file="$(rlocation "$1")"
app="$(rlocation "$2")"
[[ -f "$version_file" && -d "$app" ]] || die "start this program with 'bazel run'"
# For example `electron_win32_x64` and `modules-my_app-my_app_dir`.
archive_name="$(basename "$(dirname "$1")")"
archive_name="${archive_name##*+}"
app_name="${2#*/}"
app_name="${app_name//\//-}"
shift 2

# The runfiles contain a symlink to the `version` file. Electron must run from
# the real directory of the extracted archive.
while [[ -L "$version_file" ]]; do
    target="$(readlink "$version_file")"
    [[ "$target" == /* ]] || target="$(dirname "$version_file")/$target"
    version_file="$target"
done
dist="$(cd -P "$(dirname "$version_file")" && pwd)"
app="$(cd -P "$app" && pwd)"

if [[ -x "$dist/Electron.app/Contents/MacOS/Electron" ]]; then
    exec "$dist/Electron.app/Contents/MacOS/Electron" "$app" "$@"
fi

if [[ -x "$dist/electron" ]]; then
    exec "$dist/electron" "$app" "$@"
fi

# The Windows Electron, from WSL. A Windows program cannot start from the WSL
# file system, so copy Electron and the app to the Windows temporary folder.
[[ -f "$dist/electron.exe" ]] || die "there is no Electron program in $dist"
[[ -n "${WSL_DISTRO_NAME:-}" ]] || die "the Windows Electron starts only from WSL"
cmd="$(command -v cmd.exe)" || die "cmd.exe is not on the PATH. WSL needs its Windows interop."

# cmd.exe does not accept a current directory in the WSL file system.
windows_temp="$(cd "$(dirname "$cmd")" && "$cmd" /d /c 'echo %TEMP%' | tr -d '\r\n')"
root="$(wslpath -u "$windows_temp")/electron-run"

windows_dist="$root/dist/$archive_name-$(tr -d '\r\n' <"$dist/version")"
if [[ ! -f "$windows_dist/electron.exe" ]]; then
    echo >&2 "electron: copying Electron to $windows_temp\\electron-run (one time for each version)"

    # A cleanup of the temporary folder can leave a part of an old copy. Then
    # `mv` would put the new copy into that directory.
    rm -rf "$windows_dist" "$windows_dist.tmp"
    mkdir -p "$root/dist"
    cp -R "$dist" "$windows_dist.tmp"
    mv "$windows_dist.tmp" "$windows_dist"
fi

windows_app="$root/app/$(basename "${BUILD_WORKSPACE_DIRECTORY:-_}")-$app_name"
rm -rf "$windows_app"
mkdir -p "$windows_app"
cp -RLf "$app/." "$windows_app/"

# A program that the app starts through cmd.exe needs a current directory on
# the Windows file system.
cd "$root"
exec "$windows_dist/electron.exe" "$(wslpath -w "$windows_app")" "$@"
