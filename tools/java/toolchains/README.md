# Java Toolchains

This directory has Java toolchains that you can select instead of the hermetic default JDK of [rules_java](https://github.com/bazelbuild/rules_java).

Toolchain selection flags:
- `--java_runtime_version` — selects which JDK runs your code
- `--tool_java_runtime_version` — selects which JDK runs build tools
- `--java_language_version` — sets the Java language level for compilation

## Host JDK

`host_jdk_discovery.bzl` finds the JDKs that are installed on the machine (`JAVA_HOME` and the usual distribution directories) and uses the newest one. The host JDK runs your code and tests. The compiler (JavaBuilder) runs on the hermetic JDK of rules_java, because it needs a newer JDK than many hosts have. The language level stays at the level that the build requests. If no JDK is installed, the build stops with a message that tells you what to do.

```bash
bazel build --config=java_host //your:target
```

<!-- --- BEGIN feature:vendor_toolchains --- -->
## Amazon Corretto JDKs

These toolchains use [Amazon Corretto](https://aws.amazon.com/corretto/) JDKs, from a remote download or from a local installation.

| File | Description |
|------|-------------|
| `remote_corretto_toolchains.bzl` | Module extension for Corretto JDKs that Bazel downloads when a build needs them |
| `local_corretto_toolchains.bzl` | Module extension for Corretto JDKs that are installed on the machine |
| `local_corretto_toolchains_setup.sh`, `.ps1` | Scripts that download and install the Corretto JDKs locally |

**JDK versions**: 8, 11, 17, 21, 25

**Platforms** (remote JDKs):
- Linux: x86_64, aarch64
- macOS: x86_64, aarch64 (Apple Silicon)
- Windows: x86_64

### Remote Corretto JDKs

The remote JDKs need no setup. Bazel downloads the JDK on first use:

```bash
bazel build --config=java_17_remote_corretto_jdk //your:target
```

### Local Corretto JDKs

1. Run the setup script. It installs the JDKs into the directory that `java_segment.MODULE.bazel` reads (`~/.corretto_jdks`):
   ```bash
   ./local_corretto_toolchains_setup.sh --toolchain_root_path ~/.corretto_jdks
   ```

2. Build with the local JDK:
   ```bash
   bazel build --config=java_17_local_corretto_jdk //your:target
   ```

To use a different directory, change `unix_base_path` and `windows_base_path` in `java_segment.MODULE.bazel`.

### Integration

`java_segment.MODULE.bazel` loads the two module extensions:

- **Remote JDKs**: the `.bazelrc` configs register them with `--extra_toolchains`.
- **Local JDKs**: `register_toolchains()` registers them for all builds.

The comments in [`java_segment.MODULE.bazel`](../java_segment.MODULE.bazel) tell how `remote_java_repository` and `local_java_repository` work.

### .bazelrc configurations

```bash
# Local Corretto JDK 17, 21 or 25
--config=java_17_local_corretto_jdk

# Remote Corretto JDK 17 (downloaded on first use)
--config=java_17_remote_corretto_jdk

# Debug toolchain resolution
--config=java_17_local_corretto_jdk_debug
```

### Update the JDK versions

1. **Remote JDKs**: change the URLs, checksums and strip prefixes in `remote_corretto_toolchains.bzl`. The release pages give the data:
   - [Corretto 8](https://github.com/corretto/corretto-8/releases)
   - [Corretto 11](https://github.com/corretto/corretto-11/releases)
   - [Corretto 17](https://github.com/corretto/corretto-17/releases)
   - [Corretto 21](https://github.com/corretto/corretto-21/releases)
   - [Corretto 25](https://github.com/corretto/corretto-25/releases)

2. **Local JDKs**: run `local_corretto_toolchains_setup.sh` again. It always gets the latest versions.
<!-- --- END feature:vendor_toolchains --- -->
