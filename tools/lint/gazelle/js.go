package lint_gazelle

// --- BEGIN lang:js ---
import (
	"github.com/bazelbuild/bazel-gazelle/language"
	"github.com/bazelbuild/bazel-gazelle/rule"
)

// jsSourceKinds is the allowlist of source-rule kinds that get an
// ESLint sibling. ts_check (//tools/js:defs.bzl) is the unit of
// TypeScript sources: its target is a js_library with the sources,
// their tsconfig.json and their npm packages, and the rules of ESLint
// that use the types need all three. A plain js_library has no
// tsconfig.json, so it is not in the list.
var jsSourceKinds = map[string]bool{
	"ts_check": true,
}

// generateEslintTests emits an eslint_test sibling for each ts_check
// in the package, named "<src_name>.lint" with srcs pointing at the
// source rule and tagged "lint".
func generateEslintTests(args language.GenerateArgs) []*rule.Rule {
	if args.File == nil {
		return nil
	}
	var out []*rule.Rule
	for _, r := range args.File.Rules {
		if !jsSourceKinds[r.Kind()] {
			continue
		}
		if hasSkipTag(r) {
			continue
		}
		out = append(out, newLintRule(r.Name(), kindEslintTest, ".lint"))
	}
	return out
}

// --- END lang:js ---
