import assert from "node:assert/strict";
import { describe, it } from "node:test";

import nextConfig from "../../next.config";

describe("Next.js local development origins", () => {
  it("allows the in-app browser origin so client hydration can complete", () => {
    assert.ok(
      nextConfig.allowedDevOrigins?.includes("127.0.0.1"),
      "127.0.0.1 must be allowed or Next dev blocks client resources",
    );
  });
});
