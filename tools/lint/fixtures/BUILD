load("@rules_cc//cc:defs.bzl", "cc_binary")
load("//tools/js:defs.bzl", "ts_check")
load("//tools/lint:linters.bzl", "clang_tidy_test", "eslint_test")

# Linted by CI's C++ linter check under hermetic GCC; see the source.
# <immintrin.h> is x86 only.
cc_binary(
    name = "gcc_builtin_headers",
    testonly = True,
    srcs = ["gcc_builtin_headers.cpp"],
    target_compatible_with = ["@platforms//cpu:x86_64"],
)

clang_tidy_test(
    name = "gcc_builtin_headers.lint",
    size = "small",
    srcs = [":gcc_builtin_headers"],
    tags = ["lint"],
)

ts_check(
    name = "unawaited_promise",
    srcs = ["unawaited_promise.ts"],
)

# ESLint finds the problem in this file only if it has the types. If ESLint
# ignores the file, or has no types, this test fails.
eslint_test(
    name = "unawaited_promise.lint",
    size = "small",
    srcs = [":unawaited_promise"],
    expected_exit_code = 1,
    tags = ["lint"],
)
