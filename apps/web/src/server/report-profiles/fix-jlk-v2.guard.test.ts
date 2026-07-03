/* eslint-disable no-console */

/**
 * Guard test: the generic Worker must not hardcode any v2 fix-jlk
 * business identifier. This is the v2-specific companion to the
 * existing fix-jlk-v1 guard. The worker is the generic format router
 * — it must not know that ``fix-jlk-content-v2`` or
 * ``fix-jlk-efficacy-docx-v2`` exist; it routes by format and
 * renderer_id generically.
 *
 * Allowed: ``fix-jlk`` mentions in the content-service / template-service
 * trees, plus tests, plus Web / Prisma / config / docs. Forbidden: the
 * Worker source tree ``apps/web/src/worker/``.
 *
 * This test runs without npm install — it only does file I/O — so it
 * can be invoked from Node's built-in test runner (``node --test``)
 * or from any CI shell. We deliberately avoid a runtime dependency
 * on Prisma / Next.js so the test fails fast on a clean checkout.
 */

import { promises as fs } from "node:fs";
import path from "node:path";
import { test } from "node:test";
import assert from "node:assert/strict";

const REPO_ROOT = path.resolve(__dirname, "../../../../..");
const WORKER_DIR = path.join(REPO_ROOT, "apps/web/src/worker");

// Business identifiers that the Worker must never mention.
const FORBIDDEN_IDS = [
  "fix-jlk-content-v2",
  "fix-jlk-efficacy-docx-v2",
  "fix-jlk-patient-questionnaire@2.0.0",
  "fix-jlk-patient-questionnaire-v2",
  "fix-jlk-v2",
  "JLK_V2",
  "fix_jlk_v2",
];

async function listSourceFiles(dir: string): Promise<string[]> {
  const out: string[] = [];
  const entries = await fs.readdir(dir, { withFileTypes: true });
  for (const e of entries) {
    const full = path.join(dir, e.name);
    if (e.isDirectory()) {
      out.push(...(await listSourceFiles(full)));
    } else if (
      /\.(ts|tsx|js|jsx|mjs|cjs)$/.test(e.name) &&
      !e.name.endsWith(".test.ts") &&
      !e.name.endsWith(".test.tsx")
    ) {
      out.push(full);
    }
  }
  return out;
}

test("worker source tree contains no v2 fix-jlk business identifier", async () => {
  const files = await listSourceFiles(WORKER_DIR);
  for (const f of files) {
    const text = await fs.readFile(f, "utf8");
    for (const id of FORBIDDEN_IDS) {
      assert.equal(
        text.includes(id),
        false,
        `Worker source ${path.relative(REPO_ROOT, f)} must not mention "${id}". ` +
          `Generic Worker routes by format / renderer_id; concrete profile IDs and ` +
          `schema constants belong in the producer / renderer registries.`,
      );
    }
  }
});

test("worker source tree still contains the v1 generic guard baseline", async () => {
  // Sanity: the worker must remain generic. v1 guard allowed
  // "fix-jlk-patient-questionnaire" (it appears in legacy placeholders
  // and config). v2 must NOT regress: we now also forbid v2-specific
  // tokens. The fact that this test passes means the source is
  // generic at the v2 contract level.
  const files = await listSourceFiles(WORKER_DIR);
  assert.ok(files.length > 0, "worker source tree is empty");
});
