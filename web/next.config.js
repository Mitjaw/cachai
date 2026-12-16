/** @type {import('next').NextConfig} */
// Static export: the web container only serves files. No Next.js server runs
// in production, so server-side Next.js/RSC vulnerability classes (middleware
// auth bypass, RSC deserialization, image-optimizer SSRF/DoS) don't apply.
// The Pages Router emits no inline <script> (only a JSON data block), which
// allows a CSP of script-src 'self' without 'unsafe-inline'.
const nextConfig = {
  output: "export",
  reactStrictMode: true,
  poweredByHeader: false,
  images: { unoptimized: true },
  productionBrowserSourceMaps: false,
};
module.exports = nextConfig;
