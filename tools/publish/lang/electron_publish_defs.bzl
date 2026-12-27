"""Publish macro for Electron apps."""

load("@bazel_skylib//rules:copy_file.bzl", "copy_file")
load(
    "//tools/publish:publish_defs.bzl",
    "DEFAULT_MAVEN_GROUP",
    "artifactory_upload",
)

def electron_app_publish(
        name,
        binary_target,
        artifact_id,
        group_id = DEFAULT_MAVEN_GROUP,
        repo_name = None,
        classifier = None,
        visibility = None):
    """Publishes the package of an Electron app: a zip file with Electron and the app.

    Args:
        name: Target name (conventionally "publish").
        binary_target: Label of the electron_app. The macro publishes its
            `<binary_target>_package`.
        artifact_id: Maven artifact ID (e.g., "js-electron-app").
        group_id: Maven group ID.
        repo_name: Repository name override. If None, PUBLISH_MODE selects
            maven_release_repo or maven_snapshot_repo, falling back to
            generic_repo. Fails if nothing is configured.
        classifier: Maven classifier. The default is the system and the CPU
            that the build is for (e.g., "linux-x86_64"). "" gives none.
        visibility: Bazel visibility.
    """

    # The package has a different file name on macOS. Like the package,
    # `bazel build //...` leaves these targets out.
    zip_name = "_" + name + "_zip"
    copy_file(
        name = zip_name,
        src = binary_target + "_package",
        out = zip_name + ".zip",
        allow_symlink = True,
        tags = ["manual"],
        visibility = ["//visibility:private"],
    )

    artifactory_upload(
        name = name,
        artifact = ":" + zip_name,
        artifact_runfiles_path = "_main/" + native.package_name() + "/" + zip_name + ".zip",
        mode = "maven",
        repo_name = repo_name,
        artifact_id = artifact_id,
        group_id = group_id,
        classifier = classifier,
        packaging = "zip",
        tags = ["manual"],
        visibility = visibility,
    )
