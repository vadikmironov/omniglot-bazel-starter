"""Carrying a repo's npm packages across re-bootstrap.

A ``package.json`` is JSON, which has no comments, so it can hold neither
section markers nor a user-managed region. A re-bootstrap that replaces the
file drops every package that the repo added. So the file is merged instead,
as the Go files are (bootstrap.gomod). The starter's file is the base:

* A package that the starter's file does not have is the repo's own. It stays,
  in its section.
* A package that both files have gets the higher version when both versions
  are plain (``1.2.3``), and the starter's otherwise.
* A package of a feature (``npm_packages`` in the manifest) gets the starter's
  version always. Its version must be that of files which the re-bootstrap
  replaces, for example the Electron archives.
* A top-level key that only the repo has (``name``, ``scripts``) stays. For a
  key that both have, the starter's value is used.

The tool cannot tell a package that the repo added from one that an older
starter had and dropped: both stay.

The starter's root ``package.json`` also has the packages of the example
modules, and those modules never ship. ``starter_package_json`` removes them: a
scaffold gets only the packages that the manifest lists for the file
(``[npm_starter_packages]``) and for the selected features.
"""

import json
import re
from collections.abc import Iterable

_SECTIONS = ("dependencies", "devDependencies", "optionalDependencies", "peerDependencies")
_PLAIN_VERSION = re.compile(r"(\d+)\.(\d+)\.(\d+)(?:-([0-9A-Za-z.-]+))?")


def _version_key(spec: object) -> tuple | None:
    """Sort key for a plain version, in semver order. None for a range, an
    alias (``npm:name@1.2.3``) or a workspace reference."""
    m = _PLAIN_VERSION.fullmatch(spec) if isinstance(spec, str) else None
    if not m:
        return None
    major, minor, patch, pre = m.groups()
    release = (int(major), int(minor), int(patch))
    if pre is None:
        return (*release, (1,))  # a release outranks each prerelease of it
    ids = tuple((0, int(p), "") if p.isdigit() else (1, 0, p) for p in pre.split("."))
    return (*release, (0, ids))


def _higher(starter: str, repo: object) -> object:
    starter_key, repo_key = _version_key(starter), _version_key(repo)
    return repo if starter_key and repo_key and repo_key > starter_key else starter


def _section(data: dict, name: str) -> dict:
    value = data.get(name)
    return value if isinstance(value, dict) else {}


def _dump(data: dict) -> str:
    return json.dumps(data, indent=2, ensure_ascii=False) + "\n"


def starter_package_json(content: str, keep: Iterable[str] | None) -> str:
    """The starter's package.json as a scaffold gets it: with the packages in
    *keep* only. With None for *keep*, all the packages are the starter's."""
    if keep is None:
        return content
    wanted = set(keep)
    data = json.loads(content)
    for name in _SECTIONS:
        if name in data:
            data[name] = {package: spec for package, spec in data[name].items() if package in wanted}
            if not data[name]:
                del data[name]
    return _dump(data)


def merge_package_json(rendered: str, existing: str, _shippable: str, exact: Iterable[str] = ()) -> str:
    """*rendered*, the starter's file, with the repo's own entries of *existing*.

    A package in *exact* gets the starter's version, also when the repo's is
    higher.

    Returns *existing* unchanged when it already has all that the merge gives,
    so a re-bootstrap does not change the layout of the file. A file that is
    not a JSON object has nothing to keep, and *rendered* replaces it.
    """
    try:
        theirs = json.loads(existing)
    except ValueError:
        return rendered
    if not isinstance(theirs, dict):
        return rendered
    ours = json.loads(rendered)
    pinned = set(exact)
    starter = {package: spec for name in _SECTIONS for package, spec in _section(ours, name).items()}
    repo = {package: spec for name in _SECTIONS for package, spec in _section(theirs, name).items()}

    merged = dict(theirs)  # the key order of the repo's file
    merged.update({key: value for key, value in ours.items() if key not in _SECTIONS})
    for name in _SECTIONS:
        entries = {package: spec for package, spec in _section(theirs, name).items() if package not in starter}
        entries.update(
            {
                package: spec if package in pinned else _higher(spec, repo.get(package))
                for package, spec in _section(ours, name).items()
            }
        )
        if entries:
            merged[name] = dict(sorted(entries.items()))
        else:
            merged.pop(name, None)
    return existing if merged == theirs else _dump(merged)
