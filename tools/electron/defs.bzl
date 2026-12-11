"""Build rule for an Electron app: the app directory and the targets that start it."""

load("@rules_shell//shell:sh_binary.bzl", "sh_binary")

def _electron_app_dir_impl(ctx):
    out = ctx.actions.declare_directory(ctx.label.name)

    # Electron reads the app name and the main program from this file.
    package_json = ctx.actions.declare_file(ctx.label.name + ".package.json")
    ctx.actions.write(
        package_json,
        json.encode_indent({"name": ctx.attr.app_name, "main": ctx.attr.main}, indent = "  ") + "\n",
    )

    args = ctx.actions.args()
    args.add(out.path)
    args.add(package_json)
    args.add(ctx.attr.main)
    inputs = [package_json]
    for target, destination in ctx.attr.dirs.items():
        for f in target[DefaultInfo].files.to_list():
            args.add(f.path)
            args.add(destination)
            inputs.append(f)

    ctx.actions.run_shell(
        outputs = [out],
        inputs = inputs,
        arguments = [args],
        command = """
set -eu
out="$1"
main="$3"
mkdir -p "$out"
cp "$2" "$out/package.json"
shift 3
while [ $# -gt 0 ]; do
    mkdir -p "$out/$2"
    if [ -d "$1" ]; then
        cp -RL "$1/." "$out/$2/"
    else
        cp -L "$1" "$out/$2/"
    fi
    shift 2
done
if [ ! -f "$out/$main" ]; then
    echo "electron_app: the main program '$main' is not in the app directory" >&2
    exit 1
fi
""",
        mnemonic = "ElectronApp",
        progress_message = "Assembling Electron app %{label}",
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
)

def electron_app(name, main, dirs, app_name = None, **kwargs):
    """Assembles the directory of an Electron app and adds the targets that start it.

    Targets:
        <name>: `bazel run` starts the app in the Electron for this machine.
            Arguments after `--` go to the app.
        <name>_windows: The same in the Windows Electron, for a build in WSL.
            The target copies Electron and the app to the Windows temporary
            folder, because a Windows program cannot start from the WSL file
            system. `bazel build //...` leaves this target out.
        <name>_dir: The app directory.

    Bazel on Windows skips the three targets, because the rule has no support
    for that host. On a Windows machine, do the build in WSL.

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
    kwargs["target_compatible_with"] = kwargs.pop("target_compatible_with", []) + select({
        "@platforms//os:windows": ["@platforms//:incompatible"],
        "//conditions:default": [],
    })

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
        sh_binary(
            name = name + suffix,
            srcs = [Label("//tools/electron:run.sh")],
            args = [
                "$(rlocationpath %s)" % dist,
                "$(rlocationpath :%s)" % app_dir,
            ],
            data = [
                dist,
                ":" + app_dir,
            ],
            tags = tags + extra_tags,
            deps = [Label("@rules_shell//shell/runfiles")],
            **kwargs,
        )
