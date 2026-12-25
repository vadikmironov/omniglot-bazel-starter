#!/usr/bin/env bash
#
# Usage: check.sh REPORT LIMIT ZIPPER LIST
#
# Fails if a file in LIST needs a glibc newer than LIMIT. An ELF file has the
# name of each glibc version that it needs, for example GLIBC_2.28, as a string.

set -euo pipefail
export LC_ALL=C

report="$1" limit="$2" zipper="$3" list="$4"
status=0
unpacked="$(mktemp -d)"
trap 'rm -rf "$unpacked"' EXIT
: >"$report"

# Reads paths, each with a NUL at the end. Prints "VERSION PATH" for each file
# with a glibc version, and starts the line with "!" if it is above the limit.
newest_versions() {
    { xargs -0 -r grep -rzaoHxE 'GLIBC_[0-9]+(\.[0-9]+)+' || true; } | tr '\0' '\n' | awk -v limit="$limit" '
        function newer(a, b,    x, y, i) {
            split(a, x, "."); split(b, y, ".")
            for (i = 1; i <= 3; i++) if (x[i] + 0 != y[i] + 0) return x[i] + 0 > y[i] + 0
            return 0
        }
        match($0, /:GLIBC_[0-9.]+$/) {
            file = substr($0, 1, RSTART - 1); version = substr($0, RSTART + 7)
            if (newer(version, newest[file])) newest[file] = version
        }
        END { for (file in newest) print (newer(newest[file], limit) ? "!" : "") newest[file], file }'
}

# x86-64 or ARM64: a jar can have libraries for other CPUs too.
is_checked_cpu() {
    [[ "$(od -An -v -tx1 -N20 "$1" | tr -d ' \n')" =~ ^7f454c4602.{26}(3e|b7)00$ ]]
}

# Args: a prefix for the names in the output. Reads the lines of newest_versions.
check() {
    local version file name
    while read -r version file; do
        name="$1${file#"$unpacked"/*/}"
        if [[ "$version" == !* ]]; then
            is_checked_cpu "$file" || continue
            echo "$name needs glibc ${version#!}. The limit is $limit (//tools/glibc:limit)." >&2
            status=1
        fi
        echo "${version#!} $name" >>"$report"
    done
}

check "" < <(tr '\n' '\0' <"$list" | newest_versions)

# The files in a jar are compressed. Only the libraries: zipper stops at a jar that
# has entries for directories, and it cannot write to an absolute path.
while IFS= read -r jar; do
    mapfile -t libraries < <("$zipper" v "$jar" | cut -d ' ' -f 3- | grep -E '\.so(\.|$)')
    if ((${#libraries[@]})); then
        dir="$(mktemp -d "$unpacked/XXXXXX")"
        (cd "$dir" && "$OLDPWD/$zipper" x "$OLDPWD/$jar" "${libraries[@]}" >/dev/null)
        check "$jar: " < <(printf '%s\0' "$dir" | newest_versions)
    fi
done < <(grep '\.jar$' "$list" || true)

exit "$status"
