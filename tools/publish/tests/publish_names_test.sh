#!/usr/bin/env bash
set -euo pipefail

TESTS="${TEST_SRCDIR}/_main/tools/publish/tests"
source "${TESTS}/testlib.sh"

cpu=$(uname -m)
exe=""
case "$(uname -s)" in
    Linux) system="linux-${cpu}" ;;
    Darwin) system="macos-${cpu/arm64/aarch64}" ;;
    # The shell is an x86_64 program also on Windows for ARM.
    *-ARM64) system=windows-aarch64 exe=.exe ;;
    *) system=windows-x86_64 exe=.exe ;;
esac
# In Git Bash, `ln -s` makes a copy without this setting.
export MSYS=winsymlinks:nativestrict

assert_file_name() {
    local target="$1" expected="$2" output
    # Only the target that `bazel run` starts has a runfiles tree.
    ln -s "${TESTS}/${target}" "${TEST_TMPDIR}/${target}"
    ln -s "${TEST_SRCDIR}" "${TEST_TMPDIR}/${target}${exe}.runfiles"
    export DRY_RUN=1 PUBLISH_URL=https://test.invalid PUBLISH_VERSION=1.2.3
    output=$(PUBLISH_MAVEN_RELEASE_REPO=releases "${TEST_TMPDIR}/${target}")
    assert_contains "${output}" "/1.2.3/${expected}"$'\n' "${target}"
    output=$(PUBLISH_PLATFORM=github "${TEST_TMPDIR}/${target}")
    assert_contains "${output}" "would upload ${expected} to the release v1.2.3" "${target} on GitHub"
}

assert_file_name test_binary_bundle_publish "test-binary-1.2.3-${system}.zip"
assert_file_name test_binary_bundle_publish_no_classifier "test-binary-1.2.3.zip"
assert_file_name test_library_archive_publish "test-library-1.2.3-${system}.zip"
assert_file_name test_java_publish "test-java-lib-1.2.3.jar"
assert_file_name test_java_binary_publish "test-java-app-1.2.3.jar"
assert_file_name test_python_binary_publish "test-python-app-1.2.3-${system}.tar.gz"
assert_file_name test_electron_app_publish "test-electron-app-1.2.3-${system}.zip"

test_summary
