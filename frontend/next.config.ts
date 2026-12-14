import type { NextConfig } from "next";

// Next.js resolves this internal address when building the app.
const backend = (process.env.BACKEND_URL || "http://127.0.0.1:8000").replace(/\/+$/, "");

const nextConfig: NextConfig = {
  output: process.env.DOCKER_BUILD === "1" ? "standalone" : undefined,
  // Cloning and embedding can exceed the default 30-second proxy timeout.
  experimental: { proxyTimeout: 300_000 },
  async rewrites() {
    return ["health", "api/status", "ingest", "ask", "ask/stream"].map(path => ({
      source: `/backend/${path}`,
      destination: `${backend}/${path}`,
    }));
  },
};

export default nextConfig;
