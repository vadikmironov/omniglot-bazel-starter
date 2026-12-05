# js_electron_app

An Electron app with a React page. `main/` is the main program, which runs in
Node.js. `page/` is the page that the window shows. The `electron_app` rule from
[`//tools/electron:defs.bzl`](../../tools/electron/defs.bzl) puts the two
bundles into one app directory and adds the targets that start the app.

```bash
# Linux and macOS: start the app in the Electron for this machine
bazel run //modules/js_electron_app

# WSL: start the app in the Windows Electron
bazel run //modules/js_electron_app:js_electron_app_windows

# Check the app: the window stays hidden, and the app prints the HTML of the
# page and stops
bazel run //modules/js_electron_app -- --smoke-test
```

To see a change, run the target again. The second start signals the app that
is open and stops. If the main program changed, the open app starts again. If
only the page changed, the window loads the page again.

No automated test starts the app, because Electron needs a desktop.

The `electron` package in [`package.json`](package.json) supplies only the type
declarations. The Electron program comes from the archives in
[`electron_segment.MODULE.bazel`](../../tools/electron/electron_segment.MODULE.bazel).
Keep the two versions the same.
