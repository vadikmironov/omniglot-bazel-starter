load("@rules_shell//shell:sh_test.bzl", "sh_test")

sh_test(
    name = "create_venv_test",
    size = "small",
    srcs = ["create_venv_test.sh"],
    args = ["$(rootpath //tools/python:generate_virtual_env)"],
    data = ["//tools/python:generate_virtual_env"],
)
