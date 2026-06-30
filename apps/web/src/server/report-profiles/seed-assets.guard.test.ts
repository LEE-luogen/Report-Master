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
