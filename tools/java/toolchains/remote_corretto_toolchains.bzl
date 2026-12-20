"""
Helper module extension to configure all remote Amazon Corretto JDKs at once.
"""

load("@bazel_tools//tools/build_defs/repo:utils.bzl", "maybe")
load("@rules_java//toolchains:remote_java_repository.bzl", "remote_java_repository")

# Amazon Corretto JDK configurations
# Update these entries from the respective GitHub releases pages:
# - JDK 8: https://github.com/corretto/corretto-8/releases
# - JDK 11: https://github.com/corretto/corretto-11/releases
# - JDK 17: https://github.com/corretto/corretto-17/releases
# - JDK 21: https://github.com/corretto/corretto-21/releases
# - JDK 25: https://github.com/corretto/corretto-25/releases

_REMOTE_CORRETTO_JDK_CONFIGS_LIST = [
    # JDK 8 - https://github.com/corretto/corretto-8/releases
    struct(
        name = "remote_corretto_jdk8_linux_aarch64",
        target_compatible_with = ["@platforms//os:linux", "@platforms//cpu:aarch64"],
        sha256 = "3ac4f2ab91e48a9e8cb4816d11ae5108aaf43b641ffded6ed306c47e44fff8f1",
        strip_prefix = "amazon-corretto-8.514.01.1-linux-aarch64",
        urls = ["https://corretto.aws/downloads/resources/8.514.01.1/amazon-corretto-8.514.01.1-linux-aarch64.tar.gz"],
        version = "8",
    ),
    struct(
        name = "remote_corretto_jdk8_linux",
        target_compatible_with = ["@platforms//os:linux", "@platforms//cpu:x86_64"],
        sha256 = "7bc25b00ce9372505168791a56dd6b9452294297502c6ed50137fe2e0700e542",
        strip_prefix = "amazon-corretto-8.514.01.1-linux-x64",
        urls = ["https://corretto.aws/downloads/resources/8.514.01.1/amazon-corretto-8.514.01.1-linux-x64.tar.gz"],
        version = "8",
    ),
    struct(
        name = "remote_corretto_jdk8_macos_aarch64",
        target_compatible_with = ["@platforms//os:macos", "@platforms//cpu:aarch64"],
        sha256 = "29e7f27d601f202410b4f421155206c1cd52adb0c94513785a70ddc942b251e1",
        strip_prefix = "amazon-corretto-8.jdk/Contents/Home",
        urls = ["https://corretto.aws/downloads/resources/8.514.01.1/amazon-corretto-8.514.01.1-macosx-aarch64.tar.gz"],
        version = "8",
    ),
    struct(
        name = "remote_corretto_jdk8_macos",
        target_compatible_with = ["@platforms//os:macos", "@platforms//cpu:x86_64"],
        sha256 = "00777f05e91dc20e46b1d23cfeefa8a7728fae57badb07e31cc4ec932dac0cc5",
        strip_prefix = "amazon-corretto-8.jdk/Contents/Home",
        urls = ["https://corretto.aws/downloads/resources/8.514.01.1/amazon-corretto-8.514.01.1-macosx-x64.tar.gz"],
        version = "8",
    ),
    struct(
        name = "remote_corretto_jdk8_windows",
        target_compatible_with = ["@platforms//os:windows", "@platforms//cpu:x86_64"],
        sha256 = "73aaa322a40c9a9786075618e16384e3cadd83ef9c264ae48cf1afbd4b5f549c",
        strip_prefix = "jdk1.8.0_514",
        urls = ["https://corretto.aws/downloads/resources/8.514.01.1/amazon-corretto-8.514.01.1-windows-x64-jdk.zip"],
        version = "8",
    ),
    # JDK 11 - https://github.com/corretto/corretto-11/releases
    struct(
        name = "remote_corretto_jdk11_linux_aarch64",
        target_compatible_with = ["@platforms//os:linux", "@platforms//cpu:aarch64"],
        sha256 = "b7f3a0eb3a062094d3754cc26eab96c5656421721190782bc318cfcbebfd0904",
        strip_prefix = "amazon-corretto-11.0.33.1.1-linux-aarch64",
        urls = ["https://corretto.aws/downloads/resources/11.0.33.1.1/amazon-corretto-11.0.33.1.1-linux-aarch64.tar.gz"],
        version = "11",
    ),
    struct(
        name = "remote_corretto_jdk11_linux",
        target_compatible_with = ["@platforms//os:linux", "@platforms//cpu:x86_64"],
        sha256 = "4b97a5dbc3fb431bf6fed5f06028bcd5830d9cfc1f30655d87abd9ed74fc301c",
        strip_prefix = "amazon-corretto-11.0.33.1.1-linux-x64",
        urls = ["https://corretto.aws/downloads/resources/11.0.33.1.1/amazon-corretto-11.0.33.1.1-linux-x64.tar.gz"],
        version = "11",
    ),
    struct(
        name = "remote_corretto_jdk11_macos_aarch64",
        target_compatible_with = ["@platforms//os:macos", "@platforms//cpu:aarch64"],
        sha256 = "79b8a95fb1cf6424b0053c75bcc260b20e54becc1b6062e3918215edd796db7a",
        strip_prefix = "amazon-corretto-11.jdk/Contents/Home",
        urls = ["https://corretto.aws/downloads/resources/11.0.33.1.1/amazon-corretto-11.0.33.1.1-macosx-aarch64.tar.gz"],
        version = "11",
    ),
    struct(
        name = "remote_corretto_jdk11_macos",
        target_compatible_with = ["@platforms//os:macos", "@platforms//cpu:x86_64"],
        sha256 = "06f25f3ab5f4b3440842ded744ce0c44d12718899f5562d3cd37f772a42ea35b",
        strip_prefix = "amazon-corretto-11.jdk/Contents/Home",
        urls = ["https://corretto.aws/downloads/resources/11.0.33.1.1/amazon-corretto-11.0.33.1.1-macosx-x64.tar.gz"],
        version = "11",
    ),
    struct(
        name = "remote_corretto_jdk11_windows",
        target_compatible_with = ["@platforms//os:windows", "@platforms//cpu:x86_64"],
        sha256 = "a14687cfc240373b36277d354484ab36a45f7e604f345e7b977b21143c6e9775",
        strip_prefix = "jdk11.0.33_1",
        urls = ["https://corretto.aws/downloads/resources/11.0.33.1.1/amazon-corretto-11.0.33.1.1-windows-x64-jdk.zip"],
        version = "11",
    ),
    # JDK 17 - https://github.com/corretto/corretto-17/releases
    struct(
        name = "remote_corretto_jdk17_linux_aarch64",
        target_compatible_with = ["@platforms//os:linux", "@platforms//cpu:aarch64"],
        sha256 = "f58bea1d8fca5788081a438e46997af0fe62491ef29b6ba4d9258cbfe8eeb5bb",
        strip_prefix = "amazon-corretto-17.0.21.1.2-linux-aarch64",
        urls = ["https://corretto.aws/downloads/resources/17.0.21.1.2/amazon-corretto-17.0.21.1.2-linux-aarch64.tar.gz"],
        version = "17",
    ),
    struct(
        name = "remote_corretto_jdk17_linux",
        target_compatible_with = ["@platforms//os:linux", "@platforms//cpu:x86_64"],
        sha256 = "d8a350b5988f58e6186ddc1db584af170e9d56862816d4a578e9570d85307e2c",
        strip_prefix = "amazon-corretto-17.0.21.1.2-linux-x64",
        urls = ["https://corretto.aws/downloads/resources/17.0.21.1.2/amazon-corretto-17.0.21.1.2-linux-x64.tar.gz"],
        version = "17",
    ),
    struct(
        name = "remote_corretto_jdk17_macos_aarch64",
        target_compatible_with = ["@platforms//os:macos", "@platforms//cpu:aarch64"],
        sha256 = "111f743800958e4b013f46a53c7f86dd43a0815a0ca8407a52ed699d2d855b60",
        strip_prefix = "amazon-corretto-17.jdk/Contents/Home",
        urls = ["https://corretto.aws/downloads/resources/17.0.21.1.2/amazon-corretto-17.0.21.1.2-macosx-aarch64.tar.gz"],
        version = "17",
    ),
    struct(
        name = "remote_corretto_jdk17_macos",
        target_compatible_with = ["@platforms//os:macos", "@platforms//cpu:x86_64"],
        sha256 = "015521f588ea39cb595a05b8b40ae7151ee6b68ea56813f3011924e2e21cfcb0",
        strip_prefix = "amazon-corretto-17.jdk/Contents/Home",
        urls = ["https://corretto.aws/downloads/resources/17.0.21.1.2/amazon-corretto-17.0.21.1.2-macosx-x64.tar.gz"],
        version = "17",
    ),
    struct(
        name = "remote_corretto_jdk17_windows",
        target_compatible_with = ["@platforms//os:windows", "@platforms//cpu:x86_64"],
        sha256 = "2c8f079d861a42574718085186dccd0a15376dd6922f6abd395b4be436d780c2",
        strip_prefix = "jdk17.0.21_1",
        urls = ["https://corretto.aws/downloads/resources/17.0.21.1.2/amazon-corretto-17.0.21.1.2-windows-x64-jdk.zip"],
        version = "17",
    ),
    # JDK 21 - https://github.com/corretto/corretto-21/releases
    struct(
        name = "remote_corretto_jdk21_linux_aarch64",
        target_compatible_with = ["@platforms//os:linux", "@platforms//cpu:aarch64"],
        sha256 = "55751c47c7e3be3b33af43ccdcf3a6f4814d308390b7400477594d421bd16a53",
        strip_prefix = "amazon-corretto-21.0.13.1.2-linux-aarch64",
        urls = ["https://corretto.aws/downloads/resources/21.0.13.1.2/amazon-corretto-21.0.13.1.2-linux-aarch64.tar.gz"],
        version = "21",
    ),
    struct(
        name = "remote_corretto_jdk21_linux",
        target_compatible_with = ["@platforms//os:linux", "@platforms//cpu:x86_64"],
        sha256 = "2aaa2a9a43143b20ff0b28c8d0da27407b97dc40b160d9a2f60a26965815e948",
        strip_prefix = "amazon-corretto-21.0.13.1.2-linux-x64",
        urls = ["https://corretto.aws/downloads/resources/21.0.13.1.2/amazon-corretto-21.0.13.1.2-linux-x64.tar.gz"],
        version = "21",
    ),
    struct(
        name = "remote_corretto_jdk21_macos_aarch64",
        target_compatible_with = ["@platforms//os:macos", "@platforms//cpu:aarch64"],
        sha256 = "3e566c5b2760dc4f2199ac68b09a1b7c5381f228a336f3514a1aad4c113d474a",
        strip_prefix = "amazon-corretto-21.jdk/Contents/Home",
        urls = ["https://corretto.aws/downloads/resources/21.0.13.1.2/amazon-corretto-21.0.13.1.2-macosx-aarch64.tar.gz"],
        version = "21",
    ),
    struct(
        name = "remote_corretto_jdk21_macos",
        target_compatible_with = ["@platforms//os:macos", "@platforms//cpu:x86_64"],
        sha256 = "83095d9de2fe412151eede49e0373eeb5290bc0b82cc60cedb35e1da2d0a5ecc",
        strip_prefix = "amazon-corretto-21.jdk/Contents/Home",
        urls = ["https://corretto.aws/downloads/resources/21.0.13.1.2/amazon-corretto-21.0.13.1.2-macosx-x64.tar.gz"],
        version = "21",
    ),
    struct(
        name = "remote_corretto_jdk21_windows",
        target_compatible_with = ["@platforms//os:windows", "@platforms//cpu:x86_64"],
        sha256 = "e91d8d38fe7af1e13ddde5c65d6c0cdd62d68fe091e9003464f5b45c422fb683",
        strip_prefix = "jdk21.0.13_1",
        urls = ["https://corretto.aws/downloads/resources/21.0.13.1.2/amazon-corretto-21.0.13.1.2-windows-x64-jdk.zip"],
        version = "21",
    ),
    # JDK 25 - https://github.com/corretto/corretto-25/releases
    struct(
        name = "remote_corretto_jdk25_linux_aarch64",
        target_compatible_with = ["@platforms//os:linux", "@platforms//cpu:aarch64"],
        sha256 = "9370d3e5bcf0d165e6be4a78c3f6b57160af16d3033319af583800251eb91df2",
        strip_prefix = "amazon-corretto-25.0.5.1.2-linux-aarch64",
        urls = ["https://corretto.aws/downloads/resources/25.0.5.1.2/amazon-corretto-25.0.5.1.2-linux-aarch64.tar.gz"],
        version = "25",
    ),
    struct(
        name = "remote_corretto_jdk25_linux",
        target_compatible_with = ["@platforms//os:linux", "@platforms//cpu:x86_64"],
        sha256 = "8d2be3f035dbdb7f7475e2f7009b7dc20683bfc351ad41064218c8de596c9644",
        strip_prefix = "amazon-corretto-25.0.5.1.2-linux-x64",
        urls = ["https://corretto.aws/downloads/resources/25.0.5.1.2/amazon-corretto-25.0.5.1.2-linux-x64.tar.gz"],
        version = "25",
    ),
    struct(
        name = "remote_corretto_jdk25_macos_aarch64",
        target_compatible_with = ["@platforms//os:macos", "@platforms//cpu:aarch64"],
        sha256 = "e81e71c375ae39b85f509d31d17e74edc8e4fd7277c375c7b4b77fe26f73f233",
        strip_prefix = "amazon-corretto-25.jdk/Contents/Home",
        urls = ["https://corretto.aws/downloads/resources/25.0.5.1.2/amazon-corretto-25.0.5.1.2-macosx-aarch64.tar.gz"],
        version = "25",
    ),
    struct(
        name = "remote_corretto_jdk25_macos",
        target_compatible_with = ["@platforms//os:macos", "@platforms//cpu:x86_64"],
        sha256 = "e511959cc5a403d47a126925bf5c359a8bec73d7fe486a633b83c336bfa850a5",
        strip_prefix = "amazon-corretto-25.jdk/Contents/Home",
        urls = ["https://corretto.aws/downloads/resources/25.0.5.1.2/amazon-corretto-25.0.5.1.2-macosx-x64.tar.gz"],
        version = "25",
    ),
    struct(
        name = "remote_corretto_jdk25_windows",
        target_compatible_with = ["@platforms//os:windows", "@platforms//cpu:x86_64"],
        sha256 = "7536e55e8cd5f43ad2f91ece72255afb55cd1d467406c3019c49f518675ce24f",
        strip_prefix = "jdk25.0.5_1",
        urls = ["https://corretto.aws/downloads/resources/25.0.5.1.2/amazon-corretto-25.0.5.1.2-windows-x64-jdk.zip"],
        version = "25",
    ),
]

def _remote_corretto_toolchains_impl(_):
    for config in _REMOTE_CORRETTO_JDK_CONFIGS_LIST:
        maybe(
            remote_java_repository,
            name = config.name,
            prefix = "remote_corretto",
            version = config.version,
            target_compatible_with = config.target_compatible_with,
            sha256 = config.sha256,
            strip_prefix = config.strip_prefix,
            urls = config.urls,
        )

remote_corretto_toolchains = module_extension(
    implementation = _remote_corretto_toolchains_impl,
)
