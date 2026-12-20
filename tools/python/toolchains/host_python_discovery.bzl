"""Module extension that discovers the host Python interpreter for the local
(non-hermetic) Python toolchain, mirroring the auto-discovery of the host C++
toolchains (//tools/cpp/toolchains:host_cc_discovery.bzl).

Instead of pinning a specific interpreter path, the extension probes PATH for
the newest python3.X binary (falling back to plain python3) and wires it through
rules_python's local_runtime_repo / local_runtime_toolchains_repo:
  https://rules-python.readthedocs.io/en/latest/toolchains.html#local-toolchain

Select with --config=python_host (see .bazelrc). The generated repos are
fetched lazily, so machines without a host Python are unaffected until the
config is actually used. Refresh after an interpreter upgrade with
`bazel fetch --configure --force`.
"""

load(
    "@rules_python//python/local_toolchains:repos.bzl",
    "local_runtime_repo",
    "local_runtime_toolchains_repo",
)

def _no_host_python_impl(repository_ctx):
    repository_ctx.file("BUILD.bazel", "fail({})\n".format(repr(repository_ctx.attr.message)))

# Stands in for the host Python when there is none, so --config=python_host
# fails with a message that says what to do.
_no_host_python = repository_rule(
    implementation = _no_host_python_impl,
    attrs = {"message": attr.string(mandatory = True)},
)

def _host_python_discovery_impl(module_ctx):
    # Newest minor first; anything below 3.9 is EOL and not worth probing.
    # Bare names are resolved via which() by local_runtime_repo itself, but we
    # probe here too so a versioned binary (python3.14) wins over plain python3,
    # which distros often point at an older minor.
    interpreter = "python3"
    for minor in range(20, 8, -1):
        candidate = "python3.%d" % minor
        if module_ctx.which(candidate) != None:
            interpreter = candidate
            break

    if interpreter == "python3" and module_ctx.which("python3") == None:
        message = ("--config=python_host: no python3 found on PATH. Install Python 3, then run " +
                   "`bazel fetch --configure --force`.")
        _no_host_python(name = "host_python_repo", message = message)
        _no_host_python(name = "host_python_toolchain", message = message)
        return module_ctx.extension_metadata(reproducible = True)

    local_runtime_repo(
        name = "host_python_repo",
        interpreter_path = interpreter,
        on_failure = "fail",
    )
    local_runtime_toolchains_repo(
        name = "host_python_toolchain",
        runtimes = ["host_python_repo"],
    )

    # Machine-local discovery: keep the result out of MODULE.bazel.lock.
    return module_ctx.extension_metadata(reproducible = True)

host_python_discovery = module_extension(
    implementation = _host_python_discovery_impl,
    doc = "Discovers the newest host python3.X on PATH and wires it as a local toolchain.",
)
