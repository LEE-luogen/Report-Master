import assert from "node:assert/strict";
import { describe, it } from "node:test";
import { readFileSync } from "node:fs";
import { fileURLToPath } from "node:url";
import { dirname, join } from "node:path";

/**
 * SSOT guard (Phase-11 remediation, 阻断项 2):
 *
 * The Worker must be profile/renderer agnostic. It routes purely on the
 * draft ``format`` discriminator returned by content-service and on the
 * task's configured ``profile_id`` / ``renderer_id``. It must NEVER:
 *
 *   - hard-code a concrete business profile id (e.g. the kangcai profile),
 *   - hard-code a concrete renderer id (e.g. kangcai-docx-v2),
 *   - branch on ``isV2Renderer`` or any renderer-equality special case.
 *
 * Adding a third profile/renderer must require ZERO changes to the
 * Worker's conditional branches — this test fails loudly if anyone
 * reintroduces a hard-coded business identifier.
 */
const __dirname = dirname(fileURLToPath(import.meta.url));
const workerSource = readFileSync(join(__dirname, "index.ts"), "utf-8");

describe("worker is profile/renderer agnostic (no hard-coded kangcai)", () => {
  it("does not contain the kangcai profile id", () => {
    assert.ok(
      !workerSource.includes("jiangsu-kangcai-patient-questionnaire"),
      "worker must not hard-code the kangcai profile id",
    );
  });

  it("does not contain the kangcai renderer id", () => {
    assert.ok(
      !workerSource.includes("kangcai-docx-v2"),
      "worker must not hard-code the kangcai renderer id",
    );
  });

  it("does not branch on isV2Renderer or a renderer-equality special case", () => {
    assert.ok(
      !workerSource.includes("isV2Renderer"),
      "worker must not use an isV2Renderer special case",
    );
    assert.ok(
      !/rendererId\s*===\s*["'`]/.test(workerSource),
      "worker must not branch on a specific rendererId equality",
    );
  });

  it("routes the draft body on the format discriminator", () => {
    // The generic two-step flow keys on draftFormat === "json".
    assert.ok(
      workerSource.includes('draftFormat === "json"'),
      "worker should route /generate by draft format, not by renderer",
    );
  });
});
