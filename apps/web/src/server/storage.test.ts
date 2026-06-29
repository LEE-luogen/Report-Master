import assert from "node:assert/strict";
import { mkdir, mkdtemp, writeFile } from "node:fs/promises";
import { existsSync } from "node:fs";
import { tmpdir } from "node:os";
import { join } from "node:path";
import { afterEach, beforeEach, describe, it } from "node:test";

import { deleteJobDirectory } from "./storage";

let originalRoot: string | undefined;
let tempRoot: string;

beforeEach(async () => {
  originalRoot = process.env.STORAGE_ROOT;
  tempRoot = await mkdtemp(join(tmpdir(), "rm-storage-"));
  process.env.STORAGE_ROOT = tempRoot;
});

afterEach(() => {
  if (originalRoot === undefined) {
    delete process.env.STORAGE_ROOT;
  } else {
    process.env.STORAGE_ROOT = originalRoot;
  }
});

describe("deleteJobDirectory", () => {
  it("removes the target job directory and its contents recursively", async () => {
    const jobId = "job-target";
    const jobDir = join(tempRoot, "jobs", jobId);
    await mkdir(join(jobDir, "content"), { recursive: true });
    await mkdir(join(jobDir, "output"), { recursive: true });
    await writeFile(join(jobDir, "content", "x.md"), "x");
    await writeFile(join(jobDir, "output", "report.docx"), "doc");

    await deleteJobDirectory(jobId);

    assert.equal(existsSync(jobDir), false);
  });

  it("succeeds when the job directory does not exist", async () => {
    await deleteJobDirectory("ghost-job");
    assert.equal(existsSync(join(tempRoot, "jobs", "ghost-job")), false);
  });

  it("does not touch sibling job directories or shared data sources", async () => {
    const targetId = "job-a";
    const siblingId = "job-b";
    const dataSourceDir = join(tempRoot, "data-sources");

    await mkdir(join(tempRoot, "jobs", targetId, "output"), { recursive: true });
    await mkdir(join(tempRoot, "jobs", siblingId, "output"), { recursive: true });
    await mkdir(dataSourceDir, { recursive: true });
    await writeFile(join(tempRoot, "jobs", targetId, "output", "r.docx"), "a");
    await writeFile(join(tempRoot, "jobs", siblingId, "output", "r.docx"), "b");
    await writeFile(join(dataSourceDir, "shared.xlsx"), "shared");

    await deleteJobDirectory(targetId);

    assert.equal(existsSync(join(tempRoot, "jobs", targetId)), false);
    assert.equal(
      existsSync(join(tempRoot, "jobs", siblingId, "output", "r.docx")),
      true,
    );
    assert.equal(existsSync(join(dataSourceDir, "shared.xlsx")), true);
  });

  it("rejects job ids containing path separators or traversal", async () => {
    await assert.rejects(() => deleteJobDirectory("../etc"), /Invalid jobId/);
    await assert.rejects(() => deleteJobDirectory("a/b"), /Invalid jobId/);
    await assert.rejects(() => deleteJobDirectory(""), /Invalid jobId/);
  });
});
