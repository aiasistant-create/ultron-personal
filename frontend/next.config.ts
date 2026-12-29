import type { NextConfig } from "next";

const isTauriBuild = process.env.TAURI_BUILD === "true";

const nextConfig: NextConfig = {
  output: isTauriBuild ? "export" : undefined,
  allowedDevOrigins: ["localhost", "127.0.0.1", "10.145.30.120"],
  images: {
    unoptimized: isTauriBuild,
  },
  cacheComponents: !isTauriBuild,
  partialPrefetching: !isTauriBuild,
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
