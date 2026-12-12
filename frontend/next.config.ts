import type { NextConfig } from "next";

/**
 * The browser never calls the FastAPI backend directly: Next.js forwards every /api/* request
 * to it (docs/DECISIONS.md, D3). So the backend address is a single server-side setting.
 */
const apiBaseUrl = process.env.API_BASE_URL ?? "http://127.0.0.1:8000";

const nextConfig: NextConfig = {
  // Next.js 16 defaults: data fetching is dynamic unless cached with "use cache", and pages are
  // served as a prerendered static shell with the dynamic parts streamed in.
  cacheComponents: true,
  partialPrefetching: true,
  async rewrites() {
    return [{ source: "/api/:path*", destination: `${apiBaseUrl}/api/:path*` }];
  },
  turbopack: {
    rules: {
      "*.css": {
        loaders: ["@tailwindcss/turbopack"],
        as: "*.css",
      },
    },
  },
};

export default nextConfig;
