#!/usr/bin/env bash
# Runs under `bazel run` from the runfiles tree; BUILD_WORKSPACE_DIRECTORY is the source root.
set -euo pipefail

uv="$(realpath "{{uv}}")"
python="$(realpath "{{python}}")"
project="${BUILD_WORKSPACE_DIRECTORY}/{{project_dir}}"
venv="${BUILD_WORKSPACE_DIRECTORY}/{{destination_folder}}"

UV_PROJECT_ENVIRONMENT="${venv}" "${uv}" sync \
    --project "${project}" \
    --python "${python}" \
    --no-python-downloads \
    --all-groups \
    --locked \
    --no-progress

# Bazel deletes unused downloads from its cache, so a hermetic interpreter is
# copied into the venv, without the files that make it a Bazel package. A host
# interpreter stays a link.
if [[ "{{copy_interpreter}}" == "true" ]]; then
    bin="$(dirname "${python}")"
    root="${bin%/bin}"
    base="${venv}/base"
    rm -rf "${base}"
    # Git Bash copies a link of Windows only as the file that it points to.
    if [[ -f "${root}/python.exe" ]]; then
        cp -RL "${root}" "${base}"
    else
        cp -R "${root}" "${base}"
    fi
    rm -f "${base}/BUILD.bazel" "${base}/REPO.bazel"
    "${uv}" venv \
        --quiet \
        --allow-existing \
        --no-python-downloads \
        --python "${base}${python#"${root}"}" \
        "${venv}"
fi

scripts=bin
[[ -d "${venv}/bin" ]] || scripts=Scripts
echo "Created ${venv}; activate with: source {{destination_folder}}/${scripts}/activate"
