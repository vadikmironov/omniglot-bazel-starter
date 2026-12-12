// A preload script for ESLint.
//
// The ESLint aspect of rules_lint tells the launcher of ESLint, with the
// variable JS_BINARY__EXIT_CODE_OUTPUT_FILE, to write the exit code to a file
// and to exit with 0. The bash launcher of rules_js does that. The native
// launcher ignores the variable, so this script does it.
const fs = require("node:fs");
const path = require("node:path");

const file = process.env.JS_BINARY__EXIT_CODE_OUTPUT_FILE;
if (file) {
  process.on("exit", (code) => {
    // The path of the file is relative to the execution root, and ESLint runs
    // in a different directory.
    fs.writeFileSync(
      path.resolve(process.env.JS_BINARY__EXECROOT, file),
      String(code),
    );
    process.exitCode = 0;
  });
}
