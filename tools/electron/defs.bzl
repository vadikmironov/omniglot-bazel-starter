"""Build rule for an Electron app: the app directory, the package and the targets that start it."""

load("@aspect_rules_js//js:defs.bzl", "js_run_binary")
load("@bazel_lib//lib:copy_to_directory.bzl", "copy_to_directory_bin_action")
load("@bazel_lib//lib:expand_template.bzl", "expand_template")
load("@bazel_skylib//rules:native_binary.bzl", "native_binary")
load("@rules_pkg//pkg:mappings.bzl", "pkg_attributes", "pkg_files", "strip_prefix")
load("@rules_pkg//pkg:zip.bzl", "pkg_zip")

_COPY_TO_DIRECTORY_TOOLCHAIN = "@bazel_lib//lib:copy_to_directory_toolchain_type"

def _copy_path(f):
    """Returns the path that the copy tool gives to a file: the path in the repository of the file."""
    path = f.short_path
    if path.startswith("../"):
        path = path.split("/", 2)[2]
    return path

def _electron_app_dir_impl(ctx):
    out = ctx.actions.declare_directory(ctx.label.name)

    package_json = ctx.file.package_json
    files = [package_json]

    # The copy tool replaces the start of a path. The key of a directory ends
    # with `/`, so that it does not match a file whose name starts with the
    # name of the directory.
    new_paths = {_copy_path(package_json): "package.json"}
    for target, destination in ctx.attr.dirs.items():
        prefix = "" if destination == "." else destination + "/"
        for f in target[DefaultInfo].files.to_list():
            files.append(f)
            if f.is_directory:
                new_paths[_copy_path(f) + "/"] = prefix
            else:
                new_paths[_copy_path(f)] = prefix + f.basename

    copy_to_directory_bin_action(
        ctx,
        name = ctx.label.name,
        dst = out,
        copy_to_directory_bin = ctx.toolchains[_COPY_TO_DIRECTORY_TOOLCHAIN].copy_to_directory_info.bin,
        files = files,
        include_external_repositories = ["**"],
        replace_prefixes = new_paths,
        root_paths = [],
    )
    return [DefaultInfo(
        files = depset([out]),
        runfiles = ctx.runfiles([out]),
    )]

_electron_app_dir = rule(
    implementation = _electron_app_dir_impl,
    attrs = {
        "dirs": attr.label_keyed_string_dict(
            allow_files = True,
            mandatory = True,
        ),
        "package_json": attr.label(allow_single_file = True, mandatory = True),
    },
    toolchains = [_COPY_TO_DIRECTORY_TOOLCHAIN],
)

def _electron_package(name, app_dir, app_name, package_json, icon, tags, **kwargs):
    tags = tags + ["manual"]
    files = Label("//tools/electron:files")
    program = Label("//tools/electron:program")
    crash_dll = Label("//tools/electron:crash_dll")

    # `icon` can be a `select`, and an alias makes a label of it.
    icons = []
    if icon:
        native.alias(
            name = name + "_icon",
            actual = icon,
            tags = tags,
            **kwargs,
        )
        icons = [name + "_icon"]

    # Windows reads the icon and the name of a program from the program file. The
    # tool runs in the output tree, and the paths start at the execution root.
    exe = name + "_exe"
    js_run_binary(
        name = exe,
        srcs = [
            package_json,
            program,
        ] + icons,
        outs = [exe + ".exe"],
        args = ["../../../" + path for path in [
            "$(execpath %s)" % program,
            "$(execpath %s.exe)" % exe,
            "$(execpath %s)" % package_json,
        ] + ["$(execpath %s)" % icon for icon in icons]],
        copy_srcs_to_bin = False,
        mnemonic = "ElectronExe",
        tags = tags,
        tool = Label("//tools/electron:edit_exe"),
        **kwargs,
    )

    pkg_files(
        name = name + "_files",
        srcs = [
            app_dir,
            crash_dll,
            files,
        ] + select({
            "@platforms//os:windows": [exe],
            "//conditions:default": [program],
        }),
        # On Linux, an app can also have programs of its own.
        attributes = pkg_attributes(mode = "0755"),
        renames = {app_dir: "resources/app"} | select({
            "@platforms//os:windows": {
                crash_dll: app_name + "_wer.dll",
                exe: app_name + ".exe",
            },
            "//conditions:default": {program: app_name},
        }),
        strip_prefix = strip_prefix.from_pkg(),
        tags = tags,
        **kwargs,
    )
    pkg_zip(
        name = name + "_zip",
        srcs = [name + "_files"],
        package_dir = app_name,
        tags = tags,
        **kwargs,
    )

    macos_script = Label("//tools/electron:package_macos.sh")
    native.genrule(
        name = name + "_macos",
        srcs = [
            app_dir,
            files,
        ] + icons,
        outs = [name + "_macos.zip"],
        cmd = "$(execpath %s) '%s' $@ $(execpath %s) '%s' $(execpaths %s)" % (
            macos_script,
            app_name,
            app_dir,
            "$(execpath %s)" % icons[0] if icons else "",
            files,
        ),
        tags = tags,
        tools = [macos_script],
        **kwargs,
    )
    native.alias(
        name = name,
        actual = select({
            "@platforms//os:macos": name + "_macos",
            "//conditions:default": name + "_zip",
        }),
        tags = tags,
        **kwargs,
    )

def electron_app(name, main, dirs, app_name = None, icon = None, **kwargs):
    """Assembles the directory of an Electron app and adds the targets that start and package it.

    Targets:
        <name>: `bazel run` starts the app in the Electron for this machine.
            Arguments after `--` go to the app. On Windows, cmd.exe starts the
            app, and it reads the characters `&`, `|`, `<`, `>`, `^` and `%`
            in an argument as its own syntax.
        <name>_windows: The same in the Windows Electron, for a build in WSL.
            The target copies Electron and the app to the Windows temporary
            folder, because a Windows program cannot start from the WSL file
            system. `bazel build //...` leaves this target out.
        <name>_dir: The app directory.
        <name>_package: A zip file with Electron and the app, for the platform
            of the build. The computer that runs the app needs no Bazel. For a
            release, add `--stamp --embed_label=<version>` to the build.
            Without them, the version of the app is 0.0.0. On macOS, the
            signature of the app has no identity. `bazel build //...` leaves
            this target out.

    Args:
        name: Name of the target that starts the app.
        main: Path of the main program in the app directory, for example
            `main.cjs`. Electron runs this file in Node.js.
        dirs: The content of the app directory. Each key is a file or a
            directory target, for example a `js_bundle`. Each value is the
            directory in the app that gets it. `.` is the root.
        app_name: Name of the app. Electron derives the folder for the user
            data of the app from it. The default is `name`.
        icon: The icon of the app in its package: an `.ico` file for Windows,
            and a PNG image of 512 or 1024 pixels in each direction for macOS.
            Use a `select` to give a file to each. The default is the icon of
            Electron. On Linux, a program file has no icon.
        **kwargs: Passed to every target, for example `visibility`.
    """
    app_name = app_name or name

    # Electron reads these fields of the app.
    package_json = name + "_package_json"
    expand_template(
        name = package_json,
        out = package_json + ".json",
        stamp_substitutions = {"0.0.0": "{{BUILD_EMBED_LABEL}}"},
        template = [json.encode_indent(
            {
                "name": app_name,
                "version": "0.0.0",
                "main": main,
            },
            indent = "  ",
        )],
        **kwargs,
    )
    app_dir = name + "_dir"
    _electron_app_dir(
        name = app_dir,
        dirs = dirs,
        package_json = package_json,
        **kwargs,
    )

    tags = kwargs.pop("tags", [])
    _electron_package(name + "_package", app_dir, app_name, package_json, icon, tags, **kwargs)
    for suffix, dist, extra_tags in [
        ("", Label("//tools/electron:dist"), []),
        ("_windows", Label("//tools/electron:dist_windows"), ["manual"]),
    ]:
        launcher = name + suffix
        runfiles_paths = [
            "$(rlocationpath %s)" % dist,
            "$(rlocationpath :%s)" % app_dir,
        ]

        # The launcher for Bazel on Windows. In cmd.exe, `%*` always has all
        # the arguments, so the two paths are in the file and not in `args`.
        expand_template(
            name = launcher + "_cmd",
            out = launcher + "_cmd.cmd",
            data = [
                dist,
                ":" + app_dir,
            ],
            substitutions = {
                "{{APP}}": runfiles_paths[1],
                "{{VERSION_FILE}}": runfiles_paths[0],
            },
            tags = tags + ["manual"],
            template = Label("//tools/electron:run.cmd"),
            **kwargs,
        )
        native_binary(
            name = launcher,
            src = select({
                "@platforms//os:windows": ":" + launcher + "_cmd.cmd",
                "//conditions:default": Label("//tools/electron:run.sh"),
            }),
            out = select({
                "@platforms//os:windows": launcher + ".cmd",
                "//conditions:default": launcher,
            }),
            args = select({
                "@platforms//os:windows": [],
                "//conditions:default": runfiles_paths,
            }),
            data = [
                dist,
                ":" + app_dir,
            ] + select({
                "@platforms//os:windows": [],
                "//conditions:default": [Label("@rules_shell//shell/runfiles")],
            }),
            tags = tags + extra_tags,
            **kwargs,
        )
