# js_electron_app

An Electron app with a React page. `main/` is the main program, which runs in
Node.js. `page/` is the page that the window shows. The `electron_app` rule from
[`//tools/electron:defs.bzl`](../../tools/electron/defs.bzl) puts the two
bundles into one app directory and adds the targets that start the app.

```bash
# Linux, macOS and Windows: start the app in the Electron for this machine
bazel run //modules/js_electron_app

# WSL: start the app in the Windows Electron
bazel run //modules/js_electron_app:js_electron_app_windows

# Check the app: the window stays hidden, and the app prints the HTML of the
# page and stops
bazel run //modules/js_electron_app -- --smoke-test
```

To make a zip file with Electron and the app, build the package on the system that
it is for:

```bash
bazel build --stamp --embed_label=1.2.3 //modules/js_electron_app:js_electron_app_package
```

A computer that runs the app does not need Bazel. The program in the file has the name
of the app, and `app.getVersion()` gives the version. The program has no signature of a
known publisher, so Windows and macOS can show a warning at the first start. It has the
icon of Electron. To change that, set the `icon` attribute of `electron_app`.

To see a change, run the target again. The second start signals the app that
is open and stops. If the main program changed, the open app starts again. If
only the page changed, the window loads the page again.

No automated test starts the app, because Electron needs a desktop.

The page gets its heading from [`//modules/js_lib`](../js_lib/BUILD). To use a
library of the repository, add its target to `deps` and import its file with a
relative path, as [`page/app.tsx`](page/app.tsx) does.

The `electron` package in the root [`package.json`](../../package.json) supplies only the type
declarations. The Electron program comes from the archives in
[`extensions.bzl`](../../tools/electron/extensions.bzl). Renovate opens a pull
request for each: merge the two together.
