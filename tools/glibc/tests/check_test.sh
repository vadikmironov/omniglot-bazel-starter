#!/usr/bin/env bash
set -euo pipefail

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
    "$check" report 2.28 ./zipper list 2>errors
}

passes() { run "$@" || fail "$* must pass: $(cat errors)"; }

# Args: the text that the error must have, files
fails() {
    ! run "${@:2}" || fail "${*:2} must fail"
    grep -qF "$1" errors || fail "no '$1' in: $(cat errors)"
}

elf at_limit GLIBC_2.2.5 GLIBC_2.28
elf "with space" GLIBC_2.17
elf static
elf lib.so GLIBC_2.34 GLIBC_2.9
elf patch GLIBC_2.28.1
elf dir/sub/addon.node GLIBC_2.38
CPU='\xb7' elf arm64.so GLIBC_2.34
CPU='\x28' elf armv6.so GLIBC_2.34
printf 'text GLIBC_2.99\n' >text
printf 'GLIBC_2.99\0' >not_elf

passes at_limit "with space" static armv6.so text not_elf
grep -qxF "2.28 at_limit" report || fail "report: $(cat report)"
fails "lib.so needs glibc 2.34. The limit is 2.28" at_limit lib.so
fails "arm64.so needs glibc 2.34" arm64.so
fails "patch needs glibc 2.28.1" patch
fails "dir/sub/addon.node needs glibc 2.38" dir

mkdir jar && cp lib.so at_limit jar/
(cd jar && ../zipper cC ../new.jar native/lib.so=lib.so && ../zipper cC ../old.jar native/lib.so=at_limit)
passes old.jar
fails "new.jar: native/lib.so needs glibc 2.34" new.jar
