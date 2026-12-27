"""Publish macros for Python libraries (wheels) and applications (tar.gz).

Separated from core publish_defs.bzl to avoid a rules_python dependency
for non-Python repos.
"""

load("@rules_pkg//pkg:tar.bzl", "pkg_tar")
load("@rules_python//python:packaging.bzl", "py_wheel")
load("@rules_python//python/zipapp:py_zipapp_binary.bzl", "py_zipapp_binary")
load(
    "//tools/publish:publish_defs.bzl",
    "DEFAULT_MAVEN_GROUP",
    "artifactory_upload",
)

# Build-time placeholder — replaced by repackage_wheel.py at publish time
# with the actual PUBLISH_VERSION in metadata, dist-info dir, and filename.
_WHEEL_VERSION = "0.0.0"

def python_publish(
        name,
        library_target,
        distribution,
        repo_name = None,
        requires = [],
        python_tag = "py3",
        strip_path_prefixes = [],
        visibility = None):
    """Publishes a Python library wheel to a PyPI repository.

    Creates a py_wheel target from the library and an upload wrapper. The wheel
    is built with a placeholder version (0.0.0) and automatically repackaged
    at publish time with the actual PUBLISH_VERSION before upload.

    Args:
        name: Target name (conventionally "publish").
        library_target: Label of the py_library target.
        distribution: PyPI distribution/package name (e.g., "omniglot-bazel-starter-python-lib").
        repo_name: Repository name override. If None, resolved at runtime
            from pypi_repo flag, falling back to generic_repo. Fails if
            nothing is configured.
        requires: List of PyPI dependency strings for wheel metadata.
        python_tag: Python compatibility tag (default: "py3").
        strip_path_prefixes: Path prefixes to strip from wheel file paths.
        visibility: Bazel visibility.
    """
    wheel_name = "_" + name + "_wheel"

    # Distribution name in wheel filename uses underscores per PEP 427
    wheel_distribution = distribution.replace("-", "_")
    wheel_filename = wheel_distribution + "-" + _WHEEL_VERSION + "-" + python_tag + "-none-any.whl"

    py_wheel(
        name = wheel_name,
        distribution = wheel_distribution,
        version = _WHEEL_VERSION,
        python_tag = python_tag,
        requires = requires,
        strip_path_prefixes = strip_path_prefixes,
        deps = [library_target],
        visibility = ["//visibility:private"],
    )

    pkg = native.package_name()
    artifact_path = "_main/" + pkg + "/" + wheel_filename

    artifactory_upload(
        name = name,
        artifact = ":" + wheel_name,
        artifact_runfiles_path = artifact_path,
        mode = "pypi",
        repo_name = repo_name,
        artifact_id = wheel_distribution,
        packaging = "whl",
        visibility = visibility,
    )

def python_binary_publish(
        name,
        binary_target,
        artifact_id,
        group_id = DEFAULT_MAVEN_GROUP,
        repo_name = None,
        extra_files = [],
        classifier = None,
        visibility = None):
    """Publishes a Python application with its interpreter to Maven coordinates.

    The tar.gz has the application, its dependencies and the Python interpreter:
    - Linux, macOS: one executable file, `<binary>.pyz`. At each start, it
      unpacks itself into a temporary folder. It needs bash and unzip.
    - Windows: `<binary>.exe` and the folder of its files.

    Must live in the same package as binary_target.

    Args:
        name: Target name (conventionally "publish").
        binary_target: Label of the py_binary target. Must be in the same
            package as this macro call (e.g., ":python_app").
        artifact_id: Maven artifact ID (e.g., "python-app").
        group_id: Maven group ID.
        repo_name: Repository name override. If None, PUBLISH_MODE selects
            maven_release_repo or maven_snapshot_repo, falling back to
            generic_repo. Fails if nothing is configured.
        extra_files: Additional files to include in the tar.gz.
        classifier: Maven classifier. The default is the system and the CPU
            that the build is for (e.g., "linux-x86_64"). "" gives none.
        visibility: Bazel visibility.
    """
    if not binary_target.startswith(":"):
        fail("python_binary_publish requires binary_target in the same package; got: " + binary_target)

    # The files of one application take about 270 MB, too much for `bazel build //...`.
    tags = ["manual"]

    # The last part of the name is the name of the file in the tar.gz.
    zipapp_name = "_" + name + "/" + binary_target[1:]
    py_zipapp_binary(
        name = zipapp_name,
        binary = binary_target,
        tags = tags,
        visibility = ["//visibility:private"],
    )

    # On Windows, a zipapp needs an installed Python and takes seconds to start.
    # pkg_zip cannot replace pkg_tar: it writes ".." into the paths of runfiles.
    tar_name = "_" + name + "_tar"
    pkg_tar(
        name = tar_name,
        srcs = select({
            "@platforms//os:windows": [binary_target],
            "//conditions:default": [":" + zipapp_name],
        }) + extra_files,
        extension = "tar.gz",
        include_runfiles = select({
            "@platforms//os:windows": True,
            "//conditions:default": False,
        }),
        tags = tags,
        visibility = ["//visibility:private"],
    )

    artifactory_upload(
        name = name,
        artifact = ":" + tar_name,
        artifact_runfiles_path = "_main/" + native.package_name() + "/" + tar_name + ".tar.gz",
        mode = "maven",
        repo_name = repo_name,
        artifact_id = artifact_id,
        group_id = group_id,
        classifier = classifier,
        packaging = "tar.gz",
        tags = tags,
        visibility = visibility,
    )
