#!/usr/bin/env bash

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

app="$(rlocation "$1")"
[[ -d "$app" ]] || {
    echo >&2 "FAIL: the app directory is not in the runfiles: $1"
    exit 1
}

# `find -L`: in the test sandbox, the files of the app directory are symlinks.
fail() {
    echo >&2 "FAIL: $*"
    echo >&2 "The app directory contains:"
    (cd "$app" && find -L . -type f | sort >&2)
    exit 1
}

[[ -f "$app/main.cjs" ]] || fail "main.cjs is not at the root"
[[ -f "$app/page/index.html" ]] || fail "index.html is not in the directory page"
grep -q '"main": "main.cjs"' "$app/package.json" || fail "package.json does not name the main program"
grep -q '"name": "fixture"' "$app/package.json" || fail "package.json does not name the app"
[[ "$(find -L "$app" -type f | wc -l)" -eq 3 ]] || fail "expected 3 files"

echo "PASS"
