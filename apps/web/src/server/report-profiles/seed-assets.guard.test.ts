import assert from "node:assert/strict";
import { existsSync, readFileSync } from "node:fs";
import { dirname, join, resolve } from "node:path";
import { describe, it } from "node:test";
import { fileURLToPath } from "node:url";

const here = dirname(fileURLToPath(import.meta.url));
const webRoot = resolve(here, "../../..");
const seedSource = readFileSync(join(webRoot, "prisma/seed.ts"), "utf-8");

describe("Kangcai v2 seed asset guard", () => {
  it("references the published v2 template asset and that asset exists", () => {
    const expectedRelative =
      "../../template-service/templates/kangcai-v2/template.docx";
    assert.ok(
      seedSource.includes(expectedRelative),
      "seed must reference the kangcai-v2 template instead of the deleted v1 path",
    );
    assert.ok(
      existsSync(resolve(webRoot, "prisma", expectedRelative)),
      "the Kangcai v2 seed template must exist on disk",
    );
  });
});

describe("Fix-JLK template publication guard", () => {
  it("archives v1 while keeping v2 published for new report selection", () => {
    const v1Block = seedSource.slice(
      seedSource.indexOf("where: { id: DEFAULT_TEMPLATE_VERSION_ID },"),
      seedSource.indexOf("// ---------------------------------------------------------------------\n  // v2 TemplateVersion"),
    );
    const v2Block = seedSource.slice(
      seedSource.indexOf("where: { id: DEFAULT_TEMPLATE_VERSION_ID_V2 },"),
      seedSource.indexOf("// v2 is the new default"),
    );

    assert.match(v1Block, /update:\s*\{[\s\S]*?status:\s*"archived"/);
    assert.match(v1Block, /create:\s*\{[\s\S]*?status:\s*"archived"/);
    assert.match(v2Block, /update:\s*\{[\s\S]*?status:\s*"published"/);
    assert.match(v2Block, /create:\s*\{[\s\S]*?status:\s*"published"/);
  });
});
