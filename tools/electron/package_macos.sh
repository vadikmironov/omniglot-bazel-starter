#!/usr/bin/env bash

# Makes the macOS package of the electron_app rule (defs.bzl): a zip file with
# `<app name>.app`. Arguments: the name of the app, the zip file, the app
# directory, the icon (a PNG image, or an empty argument), `Electron.app`, then
# the license files of Electron.

set -euo pipefail

name="$1"
out="$2"
app="$3"
icon="$4"
electron="$5"
shift 5

dir="$(mktemp -d)"
trap 'rm -rf "$dir"' EXIT
bundle="$dir/$name.app"
resources="$bundle/Contents/Resources"

/usr/bin/ditto "$electron/." "$bundle"
mv "$bundle/Contents/MacOS/Electron" "$bundle/Contents/MacOS/$name"
rm "$resources/default_app.asar"
mkdir "$resources/app"
cp -RL "$app/." "$resources/app/"
cp -L "$@" "$resources/"
chmod -R u+w "$bundle"
if [[ -n "$icon" ]]; then
    /usr/bin/sips -s format icns "$icon" --out "$resources/electron.icns" >/dev/null
fi

version="$(/usr/bin/plutil -extract version raw -o - "$app/package.json")"
set_field() {
    /usr/bin/plutil -replace "$1" -string "$2" "$bundle/Contents/Info.plist"
}
set_field CFBundleDisplayName "$name"
set_field CFBundleExecutable "$name"
set_field CFBundleIdentifier "${name//[^a-zA-Z0-9.-]/-}"
set_field CFBundleName "$name"
set_field CFBundleShortVersionString "$version"
set_field CFBundleVersion "$version"

# macOS starts only signed programs on ARM64, and the changes break the
# signature of Electron.
/usr/bin/codesign --force --deep --sign - "$bundle"
/usr/bin/codesign --verify --deep --strict "$bundle"
/usr/bin/ditto -c -k --keepParent "$bundle" "$out"
