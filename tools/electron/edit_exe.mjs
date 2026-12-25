// Writes the name, the version and the icon of an app into `electron.exe`, for
// the Windows package of the electron_app rule (defs.bzl). Windows shows them in
// Explorer and in the Task Manager. Arguments: `electron.exe`, the new program,
// the package.json of the app, then the icon file if there is one.

import { readFileSync, writeFileSync } from "node:fs";
import { Data, NtExecutable, NtExecutableResource, Resource } from "resedit";

const [electron, out, packageJson, icon] = process.argv.slice(2);
const { name, version } = JSON.parse(readFileSync(packageJson, "utf8"));
const program = NtExecutable.from(readFileSync(electron));
const resources = NtExecutableResource.from(program);

const [info] = Resource.VersionInfo.fromEntries(resources.entries);
// These two fields hold only numbers, so they get no suffix such as `-rc.1`.
const numbers = /^\d+(\.\d+)*/.exec(version)?.[0] ?? "0";
info.setFileVersion(numbers);
info.setProductVersion(numbers);
info.setStringValues(info.getAllLanguagesForStringValues()[0], {
  FileDescription: name,
  FileVersion: version,
  InternalName: name,
  OriginalFilename: `${name}.exe`,
  ProductName: name,
  ProductVersion: version,
});
info.outputToResourceEntries(resources.entries);

if (icon) {
  const [group] = Resource.IconGroupEntry.fromEntries(resources.entries);
  Resource.IconGroupEntry.replaceIconsForResource(
    resources.entries,
    group.id,
    group.lang,
    Data.IconFile.from(readFileSync(icon)).icons.map((item) => item.data),
  );
}

resources.outputResource(program);
writeFileSync(out, Buffer.from(program.generate()));
