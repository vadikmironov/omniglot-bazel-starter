"""An aspect that fails the build if a program needs a glibc newer than //tools/glibc:limit."""

load("@bazel_skylib//rules:common_settings.bzl", "BuildSettingInfo")

def _is_library(file):
    return file.extension == "so" or ".so." in file.basename

def _path_to_check(file):
    # The other files of a program are sources and data. "python3.14" has the extension "14".
    if file.is_directory or _is_library(file) or file.extension in ["", "jar", "node"] or file.extension.isdigit():
        return file.path
    return None

def _glibc_aspect_impl(target, ctx):
    limit = ctx.attr._limit[BuildSettingInfo].value
    if not limit or getattr(ctx.rule.attr, "testonly", False):
        return []

    info = target[DefaultInfo]
    if info.files_to_run.executable:
        files = depset(transitive = [info.files, info.default_runfiles.files])
    elif any([_is_library(file) for file in info.files.to_list()]):
        files = info.files
    else:
        return []

    report = ctx.actions.declare_file(ctx.rule.attr.name + ".glibc")
    paths = ctx.actions.args()
    paths.use_param_file("%s", use_always = True)
    paths.set_param_file_format("multiline")
    paths.add_all(files, map_each = _path_to_check, expand_directories = False)
    ctx.actions.run(
        executable = ctx.executable._check,
        arguments = [report.path, limit, ctx.executable._zipper.path, paths],
        inputs = files,
        tools = [ctx.executable._zipper],
        outputs = [report],
        mnemonic = "GlibcCheck",
        progress_message = "Checking the glibc version of %{label}",
        # A sandbox would link the thousands of files of a Python program.
        execution_requirements = {"no-sandbox": "1"},
    )
    return [OutputGroupInfo(_validation = depset([report]))]

glibc_aspect = aspect(
    implementation = _glibc_aspect_impl,
    attrs = {
        "_check": attr.label(default = "//tools/glibc:check", executable = True, cfg = "exec"),
        "_limit": attr.label(default = "//tools/glibc:limit"),
        "_zipper": attr.label(
            default = "@bazel_tools//tools/zip:zipper",
            allow_single_file = True,
            executable = True,
            cfg = "exec",
        ),
    },
)
