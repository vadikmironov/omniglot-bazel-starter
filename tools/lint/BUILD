# gazelle:lint_ignore
#
# This BUILD defines the linter-tool binaries themselves (clang_tidy,
# pmd, spotbugs) as wrapper rules around prebuilt JARs/binaries. They
# carry no source files, so spotbugs/pmd/clang_tidy aspects produce
# no rules_lint_human output group, and any auto-generated lint_test
# would fail analysis. lint_ignore opts the entire package out.

# --- BEGIN lang:js ---
load("@aspect_rules_js//js:defs.bzl", "js_library")
# --- END lang:js ---

# --- BEGIN lang:cpp ---
load("@bazel_skylib//rules:native_binary.bzl", "native_binary")
# --- END lang:cpp ---

# --- BEGIN lang:js ---
load("@npm//:defs.bzl", "npm_link_all_packages")
load("@npm//tools/lint:eslint/package_json.bzl", eslint_bin = "bin")
# --- END lang:js ---

# --- BEGIN lang:java ---
load("@rules_java//java:defs.bzl", "java_binary")
load("//tools/java:package_defs.bzl", "log4j_build_deps", "wrap_build_deps")
# --- END lang:java ---

# --- BEGIN lang:core ---
#
# This BUILD file is derived from the aspect_rules_lint example:
# https://github.com/aspect-build/rules_lint/blob/main/example/tools/lint/BUILD.bazel
#

package(default_visibility = ["//:__subpackages__"])

# --- END lang:core ---

# --- BEGIN lang:cpp ---
native_binary(
    name = "clang_tidy",
    src = select(
        {
            "@bazel_tools//src/conditions:linux_x86_64": "//tools/cpp/llvm:clang-tidy",
            "@bazel_tools//src/conditions:linux_aarch64": "//tools/cpp/llvm:clang-tidy",
            "@bazel_tools//src/conditions:darwin_x86_64": "//tools/cpp/llvm:clang-tidy",
            "@bazel_tools//src/conditions:darwin_arm64": "//tools/cpp/llvm:clang-tidy",
            # //tools/cpp/llvm is not set up for Windows. As a workaround, you can download exes from
            # https://github.com/llvm/llvm-project/releases/tag/llvmorg-18.1.6 and make available locally.
            "@bazel_tools//src/conditions:windows_x64": "clang-tidy.exe",
        },
    ),
    # One LLVM program does the work of each tool: its name selects the tool.
    out = "clang-tidy",
    # //... must also build on Windows, where clang-tidy.exe is missing.
    tags = ["manual"],
)
# --- END lang:cpp ---

# --- BEGIN lang:java ---
java_binary(
    name = "pmd",
    # In PMD 6.x, this was the main class:
    # main_class = "net.sourceforge.pmd.PMD",
    # It changed in version 7.0
    # https://docs.pmd-code.org/pmd-doc-7.0.0/pmd_userdocs_migrating_to_pmd7.html
    main_class = "net.sourceforge.pmd.cli.PmdCli",
    runtime_deps = [] + log4j_build_deps() + wrap_build_deps(
        [
            "net.sourceforge.pmd:pmd-core",
            "net.sourceforge.pmd:pmd-java",
            "net.sourceforge.pmd:pmd-cli",
        ],
    ),
)

java_binary(
    name = "spotbugs",
    jvm_flags = [
        "--add-exports jdk.compiler/com.sun.tools.javac.api=ALL-UNNAMED",
        "--add-exports jdk.compiler/com.sun.tools.javac.file=ALL-UNNAMED",
        "--add-exports jdk.compiler/com.sun.tools.javac.parser=ALL-UNNAMED",
        "--add-exports jdk.compiler/com.sun.tools.javac.tree=ALL-UNNAMED",
        "--add-exports jdk.compiler/com.sun.tools.javac.util=ALL-UNNAMED",
    ],
    main_class = "edu.umd.cs.findbugs.LaunchAppropriateUI",
    runtime_deps = [] + log4j_build_deps() + wrap_build_deps(
        [
            "com.github.spotbugs:spotbugs",
        ],
    ),
)
# --- END lang:java ---

# --- BEGIN lang:js ---
# The npm packages of package.json in this directory: ESLint and its plugins.
# They are in a package of their own because ESLint needs TypeScript 6 under
# the name `typescript`, and the root package.json has TypeScript 7 there.
npm_link_all_packages(name = "node_modules")

config_setting(
    name = "native_js_launcher",
    flag_values = {"@aspect_rules_js//js:use_hermetic_launcher": "True"},
)

# eslint_exit_code.cjs tells you why the native launcher needs the script.
eslint_bin.eslint_binary(
    name = "eslint",
    data = ["eslint_exit_code.cjs"],
    node_options = select({
        ":native_js_launcher": ["--require=$$JS_BINARY__RUNFILES/$(rlocationpath eslint_exit_code.cjs)"],
        "//conditions:default": [],
    }),
)

js_library(
    name = "eslint_config",
    srcs = ["eslint.config.mjs"],
    deps = [
        ":node_modules/@eslint/js",
        ":node_modules/eslint",
        ":node_modules/eslint-plugin-react-hooks",
        ":node_modules/typescript-eslint",
    ],
)
# --- END lang:js ---

# --- BEGIN lang:rust ---
# Assertion script for the native rules_rust clippy gate (see
# //tools/lint:linters.bzl clippy_test): fails when captured clippy output is
# non-empty.
exports_files(["clippy_assert_empty.sh"])
# --- END lang:rust ---
