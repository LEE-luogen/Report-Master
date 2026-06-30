import type { NextConfig } from "next";

const nextConfig: NextConfig = {
  // Codex in-app browser opens the local app through 127.0.0.1. Next.js 16
  // blocks dev client resources from origins other than the hostname used by
  // the dev server unless they are explicitly allowed; without hydration,
  // Motion components remain at their server-rendered opacity: 0 state.
  allowedDevOrigins: ["127.0.0.1"],
};

export default nextConfig;
