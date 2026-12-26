#!/usr/bin/env bash
set -euo pipefail

# Not real glibc versions: the test does not depend on the limit of the repository.
# As text, 9.9 would be newer than 9.10.
OLDER=9.9 LIMIT=9.10 NEWER=9.11

check="$PWD/$CHECK"
cp "$ZIPPER" "$TEST_TMPDIR/zipper"
cd "$TEST_TMPDIR"

fail() {
    echo "FAIL: $*" >&2
    exit 1
}

# Args: path, version names. CPU is the number of the CPU in the ELF header.
CPU='\x3e'
elf() {
    mkdir -p "$(dirname "$1")"
    printf "\\x7fELF\\x02\\x01\\x01\\0\\0\\0\\0\\0\\0\\0\\0\\0\\x03\\0$CPU\\0\\0" >"$1"
    printf '%s\0' "${@:2}" >>"$1"
}

run() {
    printf '%s\n' "$@" >list
    "$check" report "$LIMIT" ./zipper list 2>errors
}

passes() { run "$@" || fail "$* must pass: $(cat errors)"; }

# Args: the text that the error must have, files
fails() {
    ! run "${@:2}" || fail "${*:2} must fail"
    grep -qF "$1" errors || fail "no '$1' in: $(cat errors)"
}

elf at_limit "GLIBC_$OLDER" "GLIBC_$LIMIT"
elf "with space" "GLIBC_$OLDER"
elf static
elf lib.so "GLIBC_$NEWER" "GLIBC_$OLDER"
elf patch "GLIBC_$LIMIT.1"
elf dir/sub/addon.node "GLIBC_$NEWER"
CPU='\xb7' elf arm64.so "GLIBC_$NEWER"
CPU='\x28' elf armv6.so "GLIBC_$NEWER"
printf 'text GLIBC_%s\n' "$NEWER" >text
printf 'GLIBC_%s\0' "$NEWER" >not_elf

passes at_limit "with space" static armv6.so text not_elf
grep -qxF "$LIMIT at_limit" report || fail "report: $(cat report)"
fails "lib.so needs glibc $NEWER. The limit is $LIMIT" at_limit lib.so
fails "arm64.so needs glibc $NEWER" arm64.so
fails "patch needs glibc $LIMIT.1" patch
fails "dir/sub/addon.node needs glibc $NEWER" dir

mkdir jar && cp lib.so at_limit jar/
(cd jar && ../zipper cC ../new.jar native/lib.so=lib.so && ../zipper cC ../old.jar native/lib.so=at_limit)
passes old.jar
fails "new.jar: native/lib.so needs glibc $NEWER" new.jar
