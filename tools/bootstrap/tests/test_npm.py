"""Unit tests for bootstrap.npm — the package.json merge across re-bootstrap."""

import json
import unittest

from bootstrap.npm import merge_package_json, starter_package_json

STARTER = """\
{
  "private": true,
  "dependencies": {
    "react": "19.3.1"
  },
  "devDependencies": {
    "@types/react": "19.3.0",
    "prettier": "3.10.1",
    "typescript": "7.0.2"
  }
}
"""

TOOLS = ["prettier", "typescript"]


def _merge(existing: dict | str, starter: str | None = None) -> dict:
    rendered = starter or starter_package_json(STARTER, TOOLS)
    text = existing if isinstance(existing, str) else json.dumps(existing, indent=2) + "\n"
    return json.loads(merge_package_json(rendered, text, rendered))


class TestStarterPackageJson(unittest.TestCase):
    """A scaffold gets the starter's file without the example modules' packages."""

    def test_keeps_only_the_listed_packages(self) -> None:
        data = json.loads(starter_package_json(STARTER, TOOLS))
        self.assertEqual(data, {"private": True, "devDependencies": {"prettier": "3.10.1", "typescript": "7.0.2"}})

    def test_a_section_that_becomes_empty_is_removed(self) -> None:
        self.assertNotIn("dependencies", json.loads(starter_package_json(STARTER, TOOLS)))

    def test_without_a_list_the_file_is_unchanged(self) -> None:
        self.assertEqual(starter_package_json(STARTER, None), STARTER)

    def test_output_is_json_with_two_spaces_and_a_final_newline(self) -> None:
        text = starter_package_json(STARTER, TOOLS)
        self.assertTrue(text.startswith('{\n  "private": true,\n'))
        self.assertTrue(text.endswith("}\n"))


class TestMergePackageJson(unittest.TestCase):
    """The starter's file is the base, and the repo's own entries stay."""

    def test_the_repos_own_packages_stay_in_their_sections(self) -> None:
        merged = _merge(
            {
                "private": True,
                "dependencies": {"react": "19.3.1", "left-pad": "1.3.0"},
                "devDependencies": {"prettier": "3.10.1", "typescript": "7.0.2", "@types/react": "19.3.0"},
            }
        )
        self.assertEqual(merged["dependencies"], {"left-pad": "1.3.0", "react": "19.3.1"})
        self.assertEqual(
            merged["devDependencies"], {"@types/react": "19.3.0", "prettier": "3.10.1", "typescript": "7.0.2"}
        )

    def test_a_package_of_the_example_modules_is_the_repos_own(self) -> None:
        """react is in the starter's file for the examples only, so a repo's
        react entry is not the starter's to change or to remove."""
        merged = _merge({"dependencies": {"react": "18.0.0"}})
        self.assertEqual(merged["dependencies"], {"react": "18.0.0"})

    def test_the_starters_packages_are_added_to_a_file_without_them(self) -> None:
        merged = _merge({"name": "app", "dependencies": {"left-pad": "1.3.0"}})
        self.assertEqual(merged["devDependencies"], {"prettier": "3.10.1", "typescript": "7.0.2"})
        self.assertEqual(merged["dependencies"], {"left-pad": "1.3.0"})
        self.assertTrue(merged["private"])

    def test_the_higher_plain_version_wins(self) -> None:
        merged = _merge({"devDependencies": {"prettier": "3.11.0", "typescript": "6.9.9"}})
        self.assertEqual(merged["devDependencies"], {"prettier": "3.11.0", "typescript": "7.0.2"})

    def test_an_exact_package_gets_the_starters_version(self) -> None:
        starter = starter_package_json(STARTER, [*TOOLS, "react"])
        for repo_version in ("19.0.0", "19.9.9"):
            repo = {"dependencies": {"react": repo_version}, "devDependencies": {"prettier": "3.11.0"}}
            merged = json.loads(merge_package_json(starter, json.dumps(repo), starter, exact=["react"]))
            self.assertEqual(merged["dependencies"], {"react": "19.3.1"})
            # The other packages keep the rule of the higher version.
            self.assertEqual(merged["devDependencies"]["prettier"], "3.11.0")

    def test_a_release_outranks_its_prerelease(self) -> None:
        merged = _merge({"devDependencies": {"prettier": "3.10.1-beta.2", "typescript": "7.0.3-rc.1"}})
        self.assertEqual(merged["devDependencies"], {"prettier": "3.10.1", "typescript": "7.0.3-rc.1"})

    def test_a_version_that_is_not_plain_gets_the_starters(self) -> None:
        merged = _merge({"devDependencies": {"prettier": "^3.99.0", "typescript": "npm:@typescript/typescript6@9.0.0"}})
        self.assertEqual(merged["devDependencies"], {"prettier": "3.10.1", "typescript": "7.0.2"})

    def test_a_starter_package_moves_to_the_starters_section(self) -> None:
        merged = _merge({"dependencies": {"prettier": "3.10.1", "left-pad": "1.3.0"}})
        self.assertEqual(merged["dependencies"], {"left-pad": "1.3.0"})
        self.assertEqual(merged["devDependencies"]["prettier"], "3.10.1")

    def test_top_level_keys_of_the_repo_stay(self) -> None:
        merged = _merge({"name": "app", "private": False, "scripts": {"x": "y"}, "type": "module"})
        self.assertEqual(merged["name"], "app")
        self.assertEqual(merged["scripts"], {"x": "y"})
        self.assertEqual(merged["type"], "module")
        self.assertTrue(merged["private"], "for a key that both have, the starter's value is used")

    def test_the_key_order_of_the_repo_is_kept_and_packages_are_sorted(self) -> None:
        rendered = starter_package_json(STARTER, TOOLS)
        existing = '{"name": "app", "devDependencies": {"zod": "1.0.0", "prettier": "3.10.1"}, "private": true}\n'
        text = merge_package_json(rendered, existing, rendered)
        self.assertEqual(list(json.loads(text)), ["name", "devDependencies", "private"])
        self.assertEqual(list(json.loads(text)["devDependencies"]), ["prettier", "typescript", "zod"])

    def test_a_file_that_needs_no_change_comes_back_byte_for_byte(self) -> None:
        """Its layout can differ from the tool's, for example after a formatter."""
        rendered = starter_package_json(STARTER, TOOLS)
        existing = '{ "devDependencies": {"typescript": "7.0.2",   "prettier": "3.10.1", "zod": "1.0.0"},\n "private": true }\n'
        self.assertEqual(merge_package_json(rendered, existing, rendered), existing)

    def test_merge_is_idempotent(self) -> None:
        rendered = starter_package_json(STARTER, TOOLS)
        once = merge_package_json(rendered, '{"dependencies": {"left-pad": "1.3.0"}}\n', rendered)
        self.assertEqual(merge_package_json(rendered, once, rendered), once)

    def test_a_file_that_is_not_a_json_object_is_replaced(self) -> None:
        rendered = starter_package_json(STARTER, TOOLS)
        for broken in ("not json", "[]", '"text"', ""):
            self.assertEqual(merge_package_json(rendered, broken, rendered), rendered)

    def test_a_section_that_is_not_an_object_is_ignored(self) -> None:
        merged = _merge({"dependencies": "oops", "devDependencies": {"zod": "1.0.0"}})
        self.assertNotIn("dependencies", merged)
        self.assertEqual(merged["devDependencies"], {"prettier": "3.10.1", "typescript": "7.0.2", "zod": "1.0.0"})

    def test_a_package_json_where_all_packages_are_the_starters(self) -> None:
        """tools/lint/package.json has no list in the manifest: a repo's own
        ESLint plugin stays, and the starter's packages follow the starter."""
        lint = '{\n  "private": true,\n  "devDependencies": {\n    "eslint": "10.16.0",\n    "typescript": "npm:@typescript/typescript6@6.0.2"\n  }\n}\n'
        existing = {
            "private": True,
            "devDependencies": {"eslint": "10.1.0", "eslint-plugin-import": "2.31.0", "typescript": "6.0.0"},
        }
        merged = _merge(existing, lint)
        self.assertEqual(
            merged["devDependencies"],
            {
                "eslint": "10.16.0",
                "eslint-plugin-import": "2.31.0",
                "typescript": "npm:@typescript/typescript6@6.0.2",
            },
        )


if __name__ == "__main__":
    unittest.main()
