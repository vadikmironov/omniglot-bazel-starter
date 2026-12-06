import { join } from "node:path";

import js from "@eslint/js";
import reactHooks from "eslint-plugin-react-hooks";
import { defineConfig } from "eslint/config";
import tseslint from "typescript-eslint";

export default defineConfig(
  {
    files: ["**/*.ts", "**/*.tsx"],
    extends: [
      js.configs.recommended,
      tseslint.configs.recommendedTypeChecked,
      reactHooks.configs.flat.recommended,
    ],
    languageOptions: {
      parserOptions: {
        projectService: true,
        // The root of the repository. The tsconfig.json of each package is
        // below it.
        tsconfigRootDir: join(import.meta.dirname, "../.."),
      },
    },
    rules: {
      "@typescript-eslint/no-floating-promises": [
        "error",
        {
          // The test functions of node:test return a promise that the test
          // runner handles.
          allowForKnownSafeCalls: [
            {
              from: "package",
              name: ["describe", "it", "suite", "test"],
              package: "node:test",
            },
          ],
        },
      ],
    },
  },
  // --- BEGIN user-managed ---
  // Your own configuration objects. A re-bootstrap keeps this region.
  // --- END user-managed ---
);
