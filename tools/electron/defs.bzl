"""Build rule for an Electron app: the app directory and the targets that start it."""

load("@bazel_lib//lib:copy_to_directory.bzl", "copy_to_directory_bin_action")
load("@bazel_lib//lib:expand_template.bzl", "expand_template")
load("@bazel_skylib//rules:native_binary.bzl", "native_binary")

_COPY_TO_DIRECTORY_TOOLCHAIN = "@bazel_lib//lib:copy_to_directory_toolchain_type"

def _copy_path(f):
    """Returns the path that the copy tool gives to a file: the path in the repository of the file."""
    path = f.short_path
    if path.startswith("../"):
        path = path.split("/", 2)[2]
    return path

def _electron_app_dir_impl(ctx):
    out = ctx.actions.declare_directory(ctx.label.name)

    # Electron reads the app name and the main program from this file.
    package_json = ctx.actions.declare_file(ctx.label.name + ".package.json")
    ctx.actions.write(
        package_json,
        json.encode_indent({"name": ctx.attr.app_name, "main": ctx.attr.main}, indent = "  ") + "\n",
    )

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
        "app_name": attr.string(mandatory = True),
        "dirs": attr.label_keyed_string_dict(
            allow_files = True,
            mandatory = True,
        ),
        "main": attr.string(mandatory = True),
    },
    toolchains = [_COPY_TO_DIRECTORY_TOOLCHAIN],
)

def electron_app(name, main, dirs, app_name = None, **kwargs):
    """Assembles the directory of an Electron app and adds the targets that start it.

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

    Args:
        name: Name of the target that starts the app.
        main: Path of the main program in the app directory, for example
            `main.cjs`. Electron runs this file in Node.js.
        dirs: The content of the app directory. Each key is a file or a
            directory target, for example a `js_bundle`. Each value is the
            directory in the app that gets it. `.` is the root.
        app_name: Name of the app. Electron derives the folder for the user
            data of the app from it. The default is `name`.
        **kwargs: Passed to every target, for example `visibility`.
    """
    app_dir = name + "_dir"
    _electron_app_dir(
        name = app_dir,
        app_name = app_name or name,
        dirs = dirs,
        main = main,
        **kwargs,
    )

    tags = kwargs.pop("tags", [])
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
