"""Integration tests — Bazel-in-Bazel end-to-end verification.

Scaffolds real repositories, injects hello-world modules, and runs
``bazel build`` and ``bazel test`` inside them. The negative lint check
scaffolds a separate lint-enabled repo, injects deliberately bad code,
regenerates the ``lint_test`` rules with ``bazel run //:lint_gen``, and
verifies that the ``lint``-tagged tests fail. It runs only for
single-language subsets (each linter once, on a small scaffold) — the
multi-language + lint graph is too large to repin within the bootstrap's
600s lock-refresh timeout.

Tagged ``manual`` so they are excluded from ``bazel test //...``.
Each subset spins up cold nested Bazel servers, so the suite is slow;
run it single-shard with a generous timeout and live progress::

    bazel test //tools/bootstrap/tests:test_integration \\
        --test_timeout=5400 --test_output=streamed

NOT sharded on purpose: shard_count is static and each shard would duplicate
the multi-GB toolchain cache, blowing a small CI runner's disk. Drive a single
subset directly when iterating::

    python -m unittest test_integration.TestIntegration.test_java_only
"""

import atexit
import json
import os
import shutil
import signal
import subprocess
import tempfile
import textwrap
import time
import unittest
from collections.abc import Callable, Iterator
from contextlib import contextmanager
from pathlib import Path

from bootstrap.manifest import BootstrapManifest, effective_languages, load_manifest, resolve_files
from bootstrap.scaffolder import refresh_lock_files, refresh_module_lock, scaffold_repo

REPO_NAME = "test_repo"

# ── Live progress logging ────────────────────────────────────────────
_START = time.monotonic()


def _log(msg: str) -> None:
    """Print a flushed, elapsed-timestamped progress marker for streamed output."""
    print(f"[+{time.monotonic() - _START:6.1f}s] {msg}", flush=True)


# ── Source root ──────────────────────────────────────────────────────


def _find_source_root() -> Path:
    return Path(__file__).resolve().parents[3]


# ── Bazel command runner ─────────────────────────────────────────────

# Every subset scaffolds into its own temp workspace, so each nested Bazel run
# has a cold output_base. They share one cache tree (downloads via
# --repository_cache, compiled action outputs via --disk_cache) so the toolchain
# set is fetched/built once and reused across subsets; without it every subset
# recompiles everything — which made the suite crawl and tripped the build
# timeout on the all-languages subset.
#
# Set $INTEGRATION_TEST_CACHE_DIR to reuse the tree across runs (e.g. an
# actions/cache path in CI); otherwise a fresh temp dir per run, which the run
# deletes when it ends. It grows to 20-30 GB, and a dev box that kept one per
# run filled its disk on the second. In CI the within-run reuse alone is the big
# win and needs no setup. If you *do* persist
# it, bound it: --disk_cache has no built-in garbage collection, so pair it with
# an eviction policy (or --experimental_disk_cache_gc_max_size) to stay under
# the runner's cache-size limit.
_SHARED_CACHE: Path | None = None


def _cache_dir() -> Path:
    global _SHARED_CACHE  # noqa: PLW0603
    if _SHARED_CACHE is None:
        env = os.environ.get("INTEGRATION_TEST_CACHE_DIR")
        if env:
            _SHARED_CACHE = Path(env)  # the caller's to keep
        else:
            # Under Bazel the tree goes in $TEST_TMPDIR, so a run killed before
            # its cleanup leaves it where Bazel clears it, not in /tmp for good.
            tmp = os.environ.get("TEST_TMPDIR")
            _SHARED_CACHE = Path(tempfile.mkdtemp(prefix="bootstrap_integ_cache_", dir=tmp))
            atexit.register(shutil.rmtree, _SHARED_CACHE, ignore_errors=True)
        _SHARED_CACHE.mkdir(parents=True, exist_ok=True)
    return _SHARED_CACHE


def _bazel(cwd: Path, command: str, *args: str, timeout: int = 1800) -> subprocess.CompletedProcess[str]:
    """Run a Bazel command in a workspace, reusing the shared cache tree.

    Cache flags are omitted for ``shutdown``/``clean`` (they reject build flags;
    ``clean --expunge`` is how each workspace's output_base is reclaimed).
    """
    cmd = ["bazel", command]
    if command not in ("shutdown", "clean"):
        cache = _cache_dir()
        cmd += [f"--repository_cache={cache / 'repo'}", f"--disk_cache={cache / 'disk'}"]
    cmd += list(args)
    return subprocess.run(  # noqa: S603
        cmd,
        cwd=cwd,
        capture_output=True,
        text=True,
        timeout=timeout,
    )


# ── Hello-world module generators ───────────────────────────────────


def _write(path: Path, content: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(textwrap.dedent(content))


def _create_python_hello(modules: Path) -> None:
    d = modules / "hello_py"
    _write(
        d / "BUILD",
        """\
        load("@rules_python//python:defs.bzl", "py_binary", "py_library", "py_test")

        py_library(name = "lib", srcs = ["hello.py"], imports = ["."])
        py_binary(name = "hello_py", srcs = ["main.py"], main = "main.py", deps = [":lib"])
        py_test(name = "hello_test", srcs = ["hello_test.py"], deps = [":lib"])
    """,
    )
    _write(
        d / "hello.py",
        """\
        def greet() -> str:
            return "Hello, World!"
    """,
    )
    _write(
        d / "main.py",
        """\
        from hello import greet

        print(greet())
    """,
    )
    _write(
        d / "hello_test.py",
        """\
        import unittest

        from hello import greet


        class GreetTest(unittest.TestCase):
            def test_greet(self) -> None:
                self.assertEqual(greet(), "Hello, World!")


        if __name__ == "__main__":
            unittest.main()
    """,
    )


def _create_cpp_hello(modules: Path) -> None:
    d = modules / "hello_cpp"
    _write(
        d / "BUILD",
        """\
        load("@rules_cc//cc:defs.bzl", "cc_binary", "cc_library", "cc_test")

        cc_library(name = "lib", srcs = ["hello.cpp"], hdrs = ["hello.h"])
        cc_binary(name = "hello_cpp", srcs = ["main.cpp"], deps = [":lib"])
        cc_test(
            name = "hello_test",
            srcs = ["hello_test.cpp"],
            deps = [":lib", "@googletest//:gtest", "@googletest//:gtest_main"],
        )
    """,
    )
    _write(
        d / "hello.h",
        """\
        #pragma once
        #include <string_view>

        inline constexpr std::string_view greet() {
            return "Hello, World!";
        }
    """,
    )
    _write(
        d / "hello.cpp",
        """\
        #include "hello.h"
    """,
    )
    _write(
        d / "main.cpp",
        """\
        #include <iostream>

        #include "hello.h"

        auto main() -> int {
            std::cout << greet() << '\\n';
            return 0;
        }
    """,
    )
    _write(
        d / "hello_test.cpp",
        """\
        #include <gtest/gtest.h>

        #include "hello.h"

        TEST(HelloTest, Greet) {
            EXPECT_EQ(greet(), "Hello, World!");
        }
    """,
    )


def _create_rust_hello(modules: Path) -> None:
    d = modules / "hello_rust"
    _write(
        d / "BUILD",
        """\
        load("@rules_rust//rust:defs.bzl", "rust_binary", "rust_library", "rust_test")

        rust_library(name = "lib", srcs = ["src/lib.rs"])
        rust_binary(name = "hello_rust", srcs = ["src/main.rs"], deps = [":lib"])
        rust_test(name = "hello_test", srcs = ["tests/hello_test.rs"], deps = [":lib"])
    """,
    )
    _write(
        d / "src" / "lib.rs",
        """\
        pub fn greet() -> &'static str {
            "Hello, World!"
        }
    """,
    )
    _write(
        d / "src" / "main.rs",
        """\
        extern crate lib;

        fn main() {
            println!("{}", lib::greet());
        }
    """,
    )
    _write(
        d / "tests" / "hello_test.rs",
        """\
        extern crate lib;

        #[test]
        fn test_greet() {
            assert_eq!(lib::greet(), "Hello, World!");
        }
    """,
    )


def _create_java_hello(modules: Path) -> None:
    d = modules / "hello_java"
    _write(
        d / "BUILD",
        """\
        load("@rules_java//java:defs.bzl", "java_binary", "java_library")
        load("//tools/java/testing:java_test_suite.bzl", "java_test_suite")

        java_library(name = "lib", srcs = ["src/main/java/hello/HelloLib.java"])

        java_binary(
            name = "hello_java",
            srcs = ["src/main/java/hello/Main.java"],
            main_class = "hello.Main",
            deps = [":lib"],
        )

        java_test_suite(
            name = "hello_test",
            srcs = ["src/test/java/hello/HelloLibTest.java"],
            deps = [":lib"],
        )
    """,
    )
    _write(
        d / "src" / "main" / "java" / "hello" / "HelloLib.java",
        """\
        package hello;

        public final class HelloLib {

            private HelloLib() {}

            public static String greet() {
                return "Hello, World!";
            }
        }
    """,
    )
    _write(
        d / "src" / "main" / "java" / "hello" / "Main.java",
        """\
        package hello;

        public final class Main {

            private Main() {}

            public static void main(String[] args) {
                System.out.println(HelloLib.greet());
            }
        }
    """,
    )
    _write(
        d / "src" / "test" / "java" / "hello" / "HelloLibTest.java",
        """\
        package hello;

        import static org.junit.jupiter.api.Assertions.assertEquals;

        import org.junit.jupiter.api.Test;

        public class HelloLibTest {

            @Test
            public void testGreet() {
                assertEquals("Hello, World!", HelloLib.greet());
            }
        }
    """,
    )


def _create_go_hello(modules: Path) -> None:
    d = modules / "hello_go"
    _write(
        d / "BUILD",
        """\
        load("@rules_go//go:def.bzl", "go_binary", "go_library", "go_test")

        go_library(name = "lib", srcs = ["hello.go"])
        go_binary(name = "hello_go", srcs = ["main.go"])
        go_test(name = "hello_test", srcs = ["hello_test.go"], embed = [":lib"])
    """,
    )
    _write(
        d / "hello.go",
        """\
        package hello_go

        // Greet returns a greeting string.
        func Greet() string {
        \treturn "Hello, World!"
        }
    """,
    )
    _write(
        d / "main.go",
        """\
        package main

        import "fmt"

        func main() {
        \tfmt.Println("Hello, World!")
        }
    """,
    )
    _write(
        d / "hello_test.go",
        """\
        package hello_go

        import "testing"

        func TestGreet(t *testing.T) {
        \tif got := Greet(); got != "Hello, World!" {
        \t\tt.Errorf("got %q, want %q", got, "Hello, World!")
        \t}
        }
    """,
    )


def _create_js_hello(modules: Path) -> None:
    """A module that needs an npm package, as the scaffold README describes:
    the package goes into the root package.json, which no lock has yet, so the
    test refreshes the pnpm lock."""
    root_package = modules.parent / "package.json"
    data = json.loads(root_package.read_text())
    data["devDependencies"]["@types/node"] = "22.20.7"
    root_package.write_text(json.dumps(data, indent=2) + "\n")

    d = modules / "hello_js"
    _write(
        d / "BUILD",
        """\
        load("@aspect_rules_js//js:defs.bzl", "js_test")
        load("//tools/js:defs.bzl", "ts_check")

        ts_check(
            name = "types",
            srcs = ["hello.ts", "hello_test.ts"],
            deps = ["//:node_modules/@types/node"],
        )

        js_test(
            name = "hello_test",
            data = [":types"],
            entry_point = "hello_test.ts",
        )
    """,
    )
    # Node.js removes the types when it loads a .ts file, so an import names the
    # .ts file and the code has no syntax that needs a compiler.
    _write(
        d / "tsconfig.json",
        """\
        {
          "extends": "../../tools/js/tsconfig.base.json",
          "compilerOptions": {
            "allowImportingTsExtensions": true,
            "erasableSyntaxOnly": true,
            "types": ["node"]
          },
          "include": ["*.ts"]
        }
    """,
    )
    _write(
        d / "hello.ts",
        """\
        export function greet(): string {
          return "Hello, World!";
        }
    """,
    )
    _write(
        d / "hello_test.ts",
        """\
        import assert from "node:assert/strict";
        import { test } from "node:test";

        import { greet } from "./hello.ts";

        test("greet", () => {
          assert.equal(greet(), "Hello, World!");
        });
    """,
    )


# Dispatch table: language → hello-world creator
_HELLO_CREATORS: dict[str, Callable[[Path], None]] = {
    "python": _create_python_hello,
    "cpp": _create_cpp_hello,
    "rust": _create_rust_hello,
    "java": _create_java_hello,
    "go": _create_go_hello,
    "js": _create_js_hello,
}


def _create_electron_hello(modules: Path) -> None:
    d = modules / "hello_electron"
    _write(
        d / "BUILD",
        """\
        load("//tools/electron:defs.bzl", "electron_app")
        load("//tools/js:defs.bzl", "js_bundle")

        js_bundle(
            name = "main_bundle",
            srcs = ["main.ts"],
            entry_points = ["main.ts"],
            external = ["electron"],
            platform = "node",
        )

        electron_app(
            name = "hello_electron",
            dirs = {":main_bundle": "."},
            main = "main.cjs",
        )
    """,
    )
    # No type check: the types of `electron` come from an npm package, and this
    # scaffold keeps the pnpm lock of the starter.
    _write(
        d / "main.ts",
        """\
        import { app } from "electron";

        void app.whenReady().then(() => {
          app.quit();
        });
    """,
    )


# Dispatch table: feature → hello-world creator. The build only makes the app
# directory and the programs that start it: Electron needs a desktop to run.
_FEATURE_HELLO_CREATORS: dict[str, Callable[[Path], None]] = {
    "electron": _create_electron_hello,
}

# The tests that ship in a tool directory, by language or feature. A scaffold
# must be able to run them.
_SHIPPED_TESTS: dict[str, str] = {
    "js": "//tools/js/...",
    "electron": "//tools/electron/...",
    "publish": "//tools/publish/...",
}


# ── Bad-code module generators (for negative lint tests) ─────────────


def _create_python_bad(modules: Path) -> None:
    d = modules / "bad_py"
    _write(
        d / "BUILD",
        """\
        load("@rules_python//python:defs.bzl", "py_library")

        py_library(name = "bad_py", srcs = ["bad.py"])
    """,
    )
    _write(
        d / "bad.py",
        """\
        import os

        x = 1
    """,
    )


def _create_cpp_bad(modules: Path) -> None:
    d = modules / "bad_cpp"
    _write(
        d / "BUILD",
        """\
        load("@rules_cc//cc:defs.bzl", "cc_library")

        cc_library(name = "bad_cpp", srcs = ["bad.cpp"])
    """,
    )
    # Use of C-style cast triggers clang-tidy cppcoreguidelines-pro-type-cstyle-cast
    _write(
        d / "bad.cpp",
        """\
        auto bad_cast() -> int {
            double x = 3.14;
            return (int)x;
        }
    """,
    )


def _create_rust_bad(modules: Path) -> None:
    d = modules / "bad_rust"
    _write(
        d / "BUILD",
        """\
        load("@rules_rust//rust:defs.bzl", "rust_library")

        rust_library(name = "bad_rust", srcs = ["bad.rs"])
    """,
    )
    # Using .len() == 0 instead of .is_empty() triggers clippy::len_zero
    _write(
        d / "bad.rs",
        """\
        pub fn check_empty(v: &Vec<i32>) -> bool {
            v.len() == 0
        }
    """,
    )


def _create_java_bad(modules: Path) -> None:
    d = modules / "bad_java"
    _write(
        d / "BUILD",
        """\
        load("@rules_java//java:defs.bzl", "java_library")

        java_library(name = "bad_java", srcs = ["src/main/java/bad/Bad.java"])
    """,
    )
    # Empty catch block triggers PMD EmptyCatchBlock
    _write(
        d / "src" / "main" / "java" / "bad" / "Bad.java",
        """\
        package bad;

        public class Bad {
            public static void doSomething() {
                try {
                    System.out.println("test");
                } catch (Exception e) {
                }
            }
        }
    """,
    )


def _create_js_bad(modules: Path) -> None:
    d = modules / "bad_js"
    _write(
        d / "BUILD",
        """\
        load("//tools/js:defs.bzl", "ts_check")

        ts_check(name = "bad_js", srcs = ["bad.ts"])
    """,
    )
    _write(
        d / "tsconfig.json",
        """\
        {
          "extends": "../../tools/js/tsconfig.base.json",
          "include": ["*.ts"]
        }
    """,
    )
    # A promise without a handler triggers @typescript-eslint/no-floating-promises.
    # ESLint finds it only with the types, and tsc accepts the file.
    _write(
        d / "bad.ts",
        """\
        async function load(): Promise<number> {
          return await Promise.resolve(1);
        }

        load();
    """,
    )


_BAD_CREATORS: dict[str, Callable[[Path], None]] = {
    "python": _create_python_bad,
    "cpp": _create_cpp_bad,
    "rust": _create_rust_bad,
    "java": _create_java_bad,
    "js": _create_js_bad,
    # Go has no rules_lint linter (nogo runs at build time) — skip
}


# ── Test class ───────────────────────────────────────────────────────


class TestIntegration(unittest.TestCase):
    """End-to-end integration tests with real Bazel invocations."""

    source_root: Path
    manifest: BootstrapManifest

    @classmethod
    def setUpClass(cls) -> None:
        cls.source_root = _find_source_root()
        cls.manifest = load_manifest(cls.source_root / "tools" / "bootstrap" / "bootstrap_manifest.toml")
        # The Java Maven repin runs an *unpinned* coursier fetch, for which
        # rules_jvm_external derives the coursier cache dir from $HOME and
        # relativizes downloaded artifact paths against it (coursier.bzl). Under
        # `bazel test` the nested Bazel's $HOME is unset/divergent, so that path
        # parse fails ("Error while trying to parse the path of file in the
        # coursier cache"). Pinning COURSIER_CACHE to a stable shared dir makes
        # Bazel and the coursier subprocess agree (pinned builds are unaffected —
        # they set COURSIER_CACHE to a repo-local dir themselves). Shared across
        # subsets so the Maven universe is downloaded once.
        os.environ["COURSIER_CACHE"] = str(_cache_dir() / "coursier")

    @contextmanager
    def _workspace(self, selected_languages: set[str], selected_features: set[str]) -> Iterator[Path]:
        """Scaffold a repo, yield it, then reclaim it — the shared setup/teardown
        for every subset (positive build/test and lint-negative alike).

        Languages required by the selected features (e.g. ``go`` for ``lint``)
        are promoted, mirroring the CLI, so composite-file section filtering and
        file resolution see the same effective language set.

        On exit the workspace's output_base is expunged (extracted toolchains run
        to GBs) and its temp dir removed. Expunging here — not via a deferred
        tearDown — keeps peak disk at ~one workspace, which matters on
        space-limited CI runners. The shared repository/disk caches survive
        (separate dirs), preserving cross-subset reuse.
        """
        languages = effective_languages(self.manifest, selected_languages, selected_features)
        label = "_".join(sorted(languages | selected_features))
        workspace = Path(tempfile.mkdtemp(prefix=f"integ_{label}_"))
        try:
            resolved = resolve_files(self.manifest, languages, selected_features)
            scaffold_repo(
                source_root=self.source_root,
                target_path=workspace,
                repo_name=REPO_NAME,
                module_dir="modules",
                selected_languages=languages,
                selected_features=selected_features,
                manifest=self.manifest,
                resolved=resolved,
            )

            # Mirror the real bootstrap (cli.py), which repins the Java Maven lock
            # after scaffolding: the shipped maven_install.json is the source's
            # full pin, but scaffolds strip palantir/jsoup (exclude) and
            # pmd/spotbugs (lint off), so without a repin rules_jvm_external's
            # input-artifacts hash never matches and `bazel build` fails. Only
            # Java is repinned here — rules_python/cargo/go don't hard-fail on a
            # lock/manifest mismatch, so their (cold, uncached, minutes-long)
            # refreshes are pure dead weight here. The pnpm lock is refreshed
            # later, after the js hello module adds its package.json.
            if "java" in languages:
                results = refresh_lock_files(target_path=workspace, repo_name=REPO_NAME, selected_languages={"java"})
                self.assertTrue(results.get("java"), "Java Maven lock repin failed")

            yield workspace
        finally:
            _bazel(workspace, "clean", "--expunge", timeout=300)
            shutil.rmtree(workspace, ignore_errors=True)

    def _assert_bazel_build(self, workspace: Path) -> None:
        """bazel build //modules/... must succeed."""
        result = _bazel(workspace, "build", "//modules/...")
        self.assertEqual(
            result.returncode,
            0,
            f"bazel build failed:\nSTDOUT:\n{result.stdout}\nSTDERR:\n{result.stderr}",
        )

    def _assert_bazel_test(self, workspace: Path, *more: str) -> None:
        """bazel test //modules/... must succeed, with the *more* patterns too."""
        result = _bazel(workspace, "test", "//modules/...", *more)
        self.assertEqual(
            result.returncode,
            0,
            f"bazel test failed:\nSTDOUT:\n{result.stdout}\nSTDERR:\n{result.stderr}",
        )

    def _assert_publish_gen(self, workspace: Path, *, images: bool) -> None:
        """bazel run //:publish_gen must add the publish targets that the build then covers."""
        result = _bazel(workspace, "run", "//:publish_gen")
        self.assertEqual(
            result.returncode,
            0,
            f"publish_gen failed:\nSTDOUT:\n{result.stdout}\nSTDERR:\n{result.stderr}",
        )
        for module in ("hello_go", "hello_py"):
            build = (workspace / "modules" / module / "BUILD").read_text()
            self.assertIn('name = "publish"', build, module)
            self.assertEqual('name = "publish_image"' in build, images, module)

    def _assert_module_lock_is_whole(self, workspace: Path) -> None:
        """The check a repo's CI runs: no module extension has a stale or missing entry."""
        result = _bazel(workspace, "mod", "deps", "--lockfile_mode=error")
        self.assertEqual(
            result.returncode,
            0,
            f"MODULE.bazel.lock is not whole:\nSTDOUT:\n{result.stdout}\nSTDERR:\n{result.stderr}",
        )

    def _assert_lint_negative(self, selected: set[str]) -> None:
        """Verify the scaffolded lint feature catches deliberately bad code.

        Scaffolds a lint-enabled repo, injects bad modules, regenerates the
        per-target ``lint_test`` rules with ``bazel run //:lint_gen``, then runs
        the ``lint``-tagged tests (excluded from the default set) and requires
        at least one to fail.
        """
        lintable = selected & _BAD_CREATORS.keys()
        if not lintable:
            return  # no lintable languages in this subset

        with self._workspace(selected, {"lint"}) as workspace:
            modules = workspace / "modules"
            for lang in lintable:
                _BAD_CREATORS[lang](modules)

            gen = _bazel(workspace, "run", "//:lint_gen")
            self.assertEqual(
                gen.returncode,
                0,
                f"lint_gen failed:\nSTDOUT:\n{gen.stdout}\nSTDERR:\n{gen.stderr}",
            )

            # The shipped gate, as CI and the README run it: each lint_test reads
            # its linter's recorded exit code. clang-tidy exits 0 on warnings, so
            # .clang-tidy's WarningsAsErrors is what makes its findings count;
            # clippy's gate asserts on captured output instead. Deliberately not
            # --@aspect_rules_lint//lint:fail_on_violation: that is rules_lint's
            # `bazel build` mode, where a non-zero linter exit fails the action
            # itself, so ruff/PMD findings surface as exit 1 rather than 3.
            result = _bazel(
                workspace,
                "test",
                "--test_tag_filters=lint",
                "//modules/...",
            )
            # Exit 3 is Bazel's "build OK, but a test failed" — exactly the lint
            # gate firing on bad code. A bare `!= 0` would also pass on exit 1
            # (analysis/build error, e.g. a lint rule referencing a sibling the
            # scaffold forgot to ship), masking a broken scaffold as a caught
            # lint. Pin to 3 so only a genuine test failure counts.
            self.assertEqual(
                result.returncode,
                3,
                f"expected lint tests to fail on bad code (exit 3), got exit {result.returncode}:\n"
                f"STDOUT:\n{result.stdout}\nSTDERR:\n{result.stderr}",
            )

    def _run_full_check(self, selected: set[str], features: set[str] | None = None) -> None:
        """Run all integration checks for a language subset, with *features* on."""
        features = features or set()
        name = ",".join(sorted(selected) + sorted(features))

        # 1. Scaffold with clean modules; build and test must pass.
        _log(f"[{name}] scaffold …")
        t0 = time.monotonic()
        with self._workspace(selected, features) as workspace:
            modules = workspace / "modules"
            for lang in selected:
                if lang in _HELLO_CREATORS:
                    _HELLO_CREATORS[lang](modules)
            for feature in features:
                if feature in _FEATURE_HELLO_CREATORS:
                    _FEATURE_HELLO_CREATORS[feature](modules)
            _log(f"[{name}] scaffold OK ({time.monotonic() - t0:.1f}s)")

            if "js" in selected:
                # The lock of the starter does not have the package that the hello
                # module added to the root package.json.
                _log(f"[{name}] pnpm lock …")
                t0 = time.monotonic()
                results = refresh_lock_files(target_path=workspace, repo_name=REPO_NAME, selected_languages={"js"})
                self.assertTrue(results.get("js"), "pnpm lock refresh failed")
                lock = (workspace / "pnpm-lock.yaml").read_text()
                self.assertIn("'@types/node':", lock, "the lock has no entry for the new package")
                # The seed lock of the starter has the `electron` package, which
                # the root package.json of a scaffold has only with the feature.
                self.assertEqual("electron@" in lock, "electron" in features, "the `electron` package in the lock")
                _log(f"[{name}] pnpm lock OK ({time.monotonic() - t0:.1f}s)")

            if "publish" in features:
                _log(f"[{name}] publish_gen …")
                t0 = time.monotonic()
                self._assert_publish_gen(workspace, images="publish_images" in features)
                _log(f"[{name}] publish_gen OK ({time.monotonic() - t0:.1f}s)")

            _log(f"[{name}] build …")
            t0 = time.monotonic()
            self._assert_bazel_build(workspace)
            _log(f"[{name}] build OK ({time.monotonic() - t0:.1f}s)")

            _log(f"[{name}] test …")
            t0 = time.monotonic()
            shipped = [_SHIPPED_TESTS[key] for key in sorted(selected | features) if key in _SHIPPED_TESTS]
            self._assert_bazel_test(workspace, *shipped)
            _log(f"[{name}] test OK ({time.monotonic() - t0:.1f}s)")

            # The bootstrap's last Bazel step. The build and the tests above
            # wrote the lock only for the module extensions they evaluated.
            _log(f"[{name}] module lock …")
            t0 = time.monotonic()
            self.assertTrue(refresh_module_lock(target_path=workspace), "module lock refresh failed")
            self._assert_module_lock_is_whole(workspace)
            _log(f"[{name}] module lock OK ({time.monotonic() - t0:.1f}s)")

        # 2. A lint-enabled scaffold must catch bad code — but only run this for
        # single-language subsets. Each linter is exercised once on a small
        # scaffold, while the multi-language + lint scaffold is avoided: its
        # ~14k-target graph makes the Java Maven repin's cold analysis blow past
        # the bootstrap's hardcoded 600s lock-refresh timeout. Multi-language
        # *positive* build/test above still runs for every subset.
        if len(selected) == 1:
            _log(f"[{name}] lint-negative …")
            t0 = time.monotonic()
            self._assert_lint_negative(selected)
            _log(f"[{name}] lint-negative OK ({time.monotonic() - t0:.1f}s)")

    # ── Representative subset tests ──────────────────────────────────

    def test_python_only(self) -> None:
        """Single language: Python."""
        self._run_full_check({"python"})

    def test_cpp_only(self) -> None:
        """Single language: C++ (LLVM toolchain)."""
        self._run_full_check({"cpp"})

    def test_rust_only(self) -> None:
        """Single language: Rust (independent toolchain)."""
        self._run_full_check({"rust"})

    def test_java_only(self) -> None:
        """Single language: Java (LLVM shared dep without C++)."""
        self._run_full_check({"java"})

    def test_go_only(self) -> None:
        """Single language: Go (nogo, go.mod)."""
        self._run_full_check({"go"})

    def test_js_only(self) -> None:
        """Single language: JavaScript / TypeScript (pnpm lock of the starter)."""
        self._run_full_check({"js"})

    def test_js_electron(self) -> None:
        """The electron feature on top of js: the app directory builds."""
        self._run_full_check({"js"}, {"electron"})

    def test_python_go_publish(self) -> None:
        """The publish feature without C++ and js: publish targets and mint, no images."""
        self._run_full_check({"python", "go"}, {"publish"})

    def test_python_go_publish_images(self) -> None:
        """The publish_images feature on top of publish: images too."""
        self._run_full_check({"python", "go"}, {"publish", "publish_images"})

    # Multi-language subsets cover cross-language integration via the positive
    # build/test only (lint-negative is single-language, see _run_full_check).
    # Two representatives are kept; the redundant python_java / python_rust_go
    # combinations are dropped to keep wall time in budget.
    def test_cpp_java(self) -> None:
        """Shared LLVM dependency — both consumers present."""
        self._run_full_check({"cpp", "java"})

    def test_all_languages(self) -> None:
        """Full set — closest to the source repo."""
        self._run_full_check({"python", "cpp", "rust", "java", "go", "js"})


if __name__ == "__main__":
    # Bazel ends a timed-out test with SIGTERM, which skips atexit. Raised as
    # KeyboardInterrupt it unwinds like Ctrl-C: each workspace is expunged and
    # the shared cache deleted.
    signal.signal(signal.SIGTERM, signal.default_int_handler)
    unittest.main()
