"""Build rules for TypeScript and React code: a bundle and a type check."""

load("@aspect_rules_esbuild//esbuild:defs.bzl", "esbuild")
load("@aspect_rules_js//js:defs.bzl", "js_library")
load("@npm//:typescript/package_json.bzl", typescript_bin = "bin")

_TSCONFIG_BASE = Label("//tools/js:tsconfig_base")

def js_bundle(name, entry_points, srcs, deps = [], platform = "browser", external = [], **kwargs):
    """Bundles TypeScript, TSX, JavaScript and CSS into one directory with esbuild.

    The output is the directory `<name>`. Each entry point becomes one file in
    it. That file contains the entry point and everything that it imports.

    With `-c opt`, esbuild minifies the output, and a browser bundle uses the
    production mode of React. In each mode, the output has a source map.

    esbuild takes its compiler settings from `//tools/js:tsconfig.base.json`. It
    does not read the tsconfig.json of a package.

    Bazel on Windows on ARM64 skips the target, because rules_esbuild has no
    esbuild program for that host.

    Args:
        name: Name of the target and of the output directory.
        entry_points: Files to start from, relative to the package. For the
            browser, esbuild copies an `.html` entry point to the output.
        srcs: The entry points and every source file that they can reach.
        deps: What the sources import: npm packages, for example
            `//:node_modules/react`, and `js_library` targets of the repository.
        platform: `browser` for a page: the output is a classic script. `node`
            for a Node.js or Electron main program: the output is a CommonJS
            file with the extension `.cjs`.
        external: Imports to leave out of the bundle. The runtime must supply
            them.
        **kwargs: Passed to the underlying esbuild target.
    """
    if platform == "browser":
        output_format = "iife"
        config = {"loader": {".html": "copy"}}
    elif platform == "node":
        output_format = "cjs"
        config = {"outExtension": {".js": ".cjs"}}
    else:
        fail("platform must be 'browser' or 'node', got '%s'" % platform)

    esbuild(
        name = name,
        srcs = srcs,
        target_compatible_with = kwargs.pop("target_compatible_with", []) + select({
            Label("//tools/js:windows_arm64"): ["@platforms//:incompatible"],
            "//conditions:default": [],
        }),
        config = config,
        entry_points = entry_points,
        external = external,
        format = output_format,
        minify = select({
            Label("//tools/js:optimized"): True,
            "//conditions:default": False,
        }),
        output_dir = True,
        platform = platform,
        # The bundle can run where the source files are absent. DevTools then
        # reads the sources from the source map.
        sources_content = True,
        # Without this argument, the rule converts the code to ES2015.
        target = ["esnext"],
        tsconfig = _TSCONFIG_BASE,
        deps = deps,
        **kwargs,
    )

_TYPESCRIPT_EXTENSIONS = ["ts", "tsx", "mts", "cts"]

def _tsc_config_impl(ctx):
    package = ctx.label.package
    prefix = package + "/" if package else ""
    to_root = "../" * len(package.split("/")) if package else ""

    def from_package(file):
        path = file.short_path
        return "./" + path[len(prefix):] if path.startswith(prefix) else to_root + path

    files = [
        from_package(file)
        for file in ctx.files.srcs
        if file.extension in _TYPESCRIPT_EXTENSIONS
    ]
    if not files:
        fail("%s has no TypeScript file in srcs" % ctx.label)

    config = ctx.actions.declare_file(ctx.label.name + ".json")
    ctx.actions.write(config, json.encode_indent({
        "extends": from_package(ctx.file.tsconfig),
        "files": files,
        "include": [],
    }))
    return [DefaultInfo(files = depset([config]))]

# Without a sandbox, for example on Windows, the output tree can have files that
# are not inputs of the action, such as a source that was removed. An `include`
# pattern selects them too, so tsc gets a list of the declared sources.
_tsc_config = rule(
    implementation = _tsc_config_impl,
    attrs = {
        "srcs": attr.label_list(allow_files = True, mandatory = True),
        "tsconfig": attr.label(allow_single_file = [".json"], mandatory = True),
    },
)

def ts_check(name, srcs, tsconfig = "tsconfig.json", deps = [], tags = [], visibility = None, testonly = None, **kwargs):
    """Checks the types of TypeScript sources with tsc. A type error fails the build.

    esbuild removes the types and does not check them, so this rule is the only
    check. To stop a bundle when the types are wrong, add this target to the
    `srcs` of the bundle.

    The target is a `js_library` of the sources, which builds only when the
    types are correct. With the `lint` feature, `bazel run //:lint_gen` adds an
    ESLint test for it. The tag `no-lint` prevents that.

    Args:
        name: Name of the target. The type check is `<name>_tsc`, and its output
            is `<name>.tsbuildinfo`.
        srcs: The TypeScript sources to check. The check reads each of them,
            and no other file unless one of them imports it.
        tsconfig: The compiler settings of the package. It must extend
            `//tools/js:tsconfig.base.json`. Its `include` is for the editor and
            ESLint: the check does not use it.
        deps: What the sources import: npm packages with their type packages,
            for example `//:node_modules/@types/react`, and `js_library` targets
            of the repository.
        tags: Tags for the two targets.
        visibility: Visibility of the two targets.
        testonly: If True, only tests and other testonly targets can use the
            two targets.
        **kwargs: Passed to the underlying js_run_binary target.
    """
    config = name + "_tsconfig"
    _tsc_config(
        name = config,
        srcs = srcs,
        tsconfig = tsconfig,
        tags = tags,
        testonly = testonly,
        visibility = ["//visibility:private"],
    )
    typescript_bin.tsc(
        name = name + "_tsc",
        srcs = srcs + deps + [tsconfig, _TSCONFIG_BASE, ":" + config],
        args = [
            "--project",
            config + ".json",
            "--noEmit",
            "--incremental",
            "--tsBuildInfoFile",
            name + ".tsbuildinfo",
        ],
        chdir = native.package_name(),
        outs = [name + ".tsbuildinfo"],
        tags = tags,
        visibility = visibility,
        testonly = testonly,
        **kwargs,
    )
    js_library(
        name = name,
        srcs = srcs + [tsconfig, ":" + name + "_tsc"],
        deps = deps + [_TSCONFIG_BASE],
        tags = tags,
        visibility = visibility,
        testonly = testonly,
    )
