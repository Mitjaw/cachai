/** @type {import('next').NextConfig} */
const nextConfig = {
  output: "standalone",
  reactStrictMode: true,
  // In production Caddy routes /api/* straight to the API container; this
  // rewrite keeps relative URLs working in `next dev` / direct web hits.
  async rewrites() {
    return [{ source: "/api/:path*", destination: (process.env.API_URL || "http://api:8000") + "/api/:path*" }];
  },
};
module.exports = nextConfig;
