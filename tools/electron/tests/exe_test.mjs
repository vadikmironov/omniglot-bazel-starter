import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import { Data, NtExecutable, NtExecutableResource, Resource } from "resedit";

const [exe, icon] = process.argv.slice(2);
const { entries } = NtExecutableResource.from(
  NtExecutable.from(readFileSync(exe)),
);

const [info] = Resource.VersionInfo.fromEntries(entries);
const [language] = info.getAllLanguagesForStringValues();
const { FileDescription, ProductName, ProductVersion } =
  info.getStringValues(language);
assert.deepEqual(
  { FileDescription, ProductName, ProductVersion },
  {
    FileDescription: "fixture",
    ProductName: "fixture",
    ProductVersion: "0.0.0",
  },
);

const [group] = Resource.IconGroupEntry.fromEntries(entries);
const images = group.getIconItemsFromEntries(entries);
const expected = Data.IconFile.from(readFileSync(icon)).icons;
assert.deepEqual(
  images.map((image) => Buffer.from(image.bin)),
  expected.map((item) => Buffer.from(item.data.bin)),
);
