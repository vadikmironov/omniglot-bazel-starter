#!/usr/bin/env bash
set -euo pipefail

pnpm="$1"
shift

if [[ -z "${BUILD_WORKSPACE_DIRECTORY:-}" ]]; then
    echo "pnpm_lock: run this with 'bazel run', not directly" >&2
    exit 1
fi

# In a CI environment, pnpm does not change the lock unless it gets
# `--no-frozen-lockfile`. To only check the lock, add `-- --frozen-lockfile`.
exec "$pnpm" --dir "$BUILD_WORKSPACE_DIRECTORY" install --lockfile-only --no-frozen-lockfile "$@"
