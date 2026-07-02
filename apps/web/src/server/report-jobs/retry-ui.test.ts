import assert from "node:assert/strict";
import { describe, it } from "node:test";

import { ensureRetryRequestId, isRetryableStatus } from "./retry";

describe("retry UI production rules", () => {
  it("shows retry only for failed terminal statuses", () => {
    assert.equal(isRetryableStatus("failed"), true);
    assert.equal(isRetryableStatus("content_failed"), true);
    assert.equal(isRetryableStatus("template_failed"), true);
    assert.equal(isRetryableStatus("completed"), false);
    assert.equal(isRetryableStatus("review_required"), false);
  });

  it("reuses a request id during one submission", () => {
    assert.equal(ensureRetryRequestId("existing", () => "new"), "existing");
  });

  it("creates a new request id after a failed submission cleared it", () => {
    assert.equal(ensureRetryRequestId(null, () => "replacement"), "replacement");
  });
});
