load("@rules_python//python:defs.bzl", "py_test")

# The suites tagged `external` read the live source tree (manifest, composite
# files, whole tool directories) through their resolved __file__ path, not
# through declared inputs, so a cached result can outlive the tree it judged.
# The tag makes Bazel run them every time, locally and in CI.

py_test(
    name = "test_processor",
    size = "small",
    srcs = ["test_processor.py"],
    deps = ["//tools/bootstrap:bootstrap_lib"],
)

py_test(
    name = "test_gomod",
    size = "small",
    srcs = ["test_gomod.py"],
    deps = ["//tools/bootstrap:bootstrap_lib"],
)

py_test(
    name = "test_npm",
    size = "small",
    srcs = ["test_npm.py"],
    deps = ["//tools/bootstrap:bootstrap_lib"],
)

py_test(
    name = "test_manifest",
    size = "small",
    srcs = ["test_manifest.py"],
    tags = ["external"],
    deps = ["//tools/bootstrap:bootstrap_lib"],
)

py_test(
    name = "test_scaffolder",
    # ~5 s on Linux, but up to 220 s on a Windows ARM64 CI runner, and a slow
    # one passes medium's 300 s limit.
    size = "medium",
    timeout = "long",
    srcs = ["test_scaffolder.py"],
    local = True,
    tags = ["external"],
    deps = ["//tools/bootstrap:bootstrap_lib"],
)

py_test(
    name = "test_regression",
    size = "small",
    srcs = ["test_regression.py"],
    local = True,
    tags = ["external"],
    deps = ["//tools/bootstrap:bootstrap_lib"],
)

py_test(
    name = "test_rebootstrap",
    # ~5 s on Linux, but up to 165 s on a Windows ARM64 CI runner, and a slow
    # one passes medium's 300 s limit.
    size = "medium",
    timeout = "long",
    srcs = ["test_rebootstrap.py"],
    local = True,
    tags = ["external"],
    deps = ["//tools/bootstrap:bootstrap_lib"],
)

py_test(
    name = "test_integration",
    size = "enormous",
    timeout = "eternal",
    srcs = ["test_integration.py"],
    local = True,
    tags = [
        "external",
        "manual",
    ],
    deps = ["//tools/bootstrap:bootstrap_lib"],
)
