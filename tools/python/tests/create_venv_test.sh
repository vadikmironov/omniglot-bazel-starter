#!/usr/bin/env bash
# Creates a venv for a project without dependencies, and checks that the venv
# does not link to the interpreter in Bazel's cache or contain a Bazel package.
set -euo pipefail

fail() {
    echo "FAIL: $*" >&2
    exit 1
}

export BUILD_WORKSPACE_DIRECTORY="${TEST_TMPDIR}/workspace"
export UV_CACHE_DIR="${TEST_TMPDIR}/uv-cache"
export UV_OFFLINE=1

project="${BUILD_WORKSPACE_DIRECTORY}/tools/python"
venv="${BUILD_WORKSPACE_DIRECTORY}/.venv"

mkdir -p "${project}"
cat >"${project}/pyproject.toml" <<'TOML'
[project]
name = "create-venv-test"
version = "0.0.0"
requires-python = ">=3.9"
TOML
cat >"${project}/uv.lock" <<'TOML'
version = 1
requires-python = ">=3.9"

[[package]]
name = "create-venv-test"
version = "0.0.0"
source = { virtual = "." }
TOML

# The second run refreshes the venv of the first run.
for run in 1 2; do
    "$1"
    python="${venv}/bin/python"
    [[ -d "${venv}/bin" ]] || python="${venv}/Scripts/python.exe"
    "${python}" -c "import ssl, venv" || fail "run ${run}: the interpreter does not work"
    for cached in ../*/bin/python3*; do
        [[ ! "${python}" -ef "${cached}" ]] || fail "run ${run}: the venv links to ${cached}"
    done
    packages="$(find "${venv}" -name BUILD -o -name BUILD.bazel)"
    [[ -z "${packages}" ]] || fail "run ${run}: Bazel packages in the venv: ${packages}"
done
