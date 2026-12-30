import type { NextConfig } from "next";

const isDev = process.env.NODE_ENV !== "production";

// Content Security Policy tailored for Next.js App Router, Monaco Editor, and Live Preview
const cspDirectives = [
  "default-src 'self'",
  // Next.js App Router inline bootstrap scripts + Monaco editor bundle from jsdelivr
  "script-src 'self' 'unsafe-inline' 'unsafe-eval' https://cdn.jsdelivr.net",
  // Tailwind inline styles + Monaco dynamic syntax styles + Google fonts
  "style-src 'self' 'unsafe-inline' https://fonts.googleapis.com https://cdn.jsdelivr.net",
  // Images from self, data URIs, and blob URIs
  "img-src 'self' data: blob: https:",
  // Fonts from self, data URIs, and Monaco codicons from jsdelivr
  "font-src 'self' data: https://fonts.gstatic.com https://cdn.jsdelivr.net",
  // Monaco web workers run as blob: URLs
  "worker-src 'self' blob:",
  // API endpoints + Monaco asset downloads (+ HMR websocket in dev)
  `connect-src 'self' https://cdn.jsdelivr.net ws: wss: http://localhost:* http://127.0.0.1:*`,
  // Django preview iframe runs from same origin /api/v1/preview/proxy/, VS Code workspace runs on localhost
  "frame-src 'self' http://localhost:* http://127.0.0.1:*",
  // Prevent clickjacking / embedding from untrusted external origins
  "frame-ancestors 'self'",
  "object-src 'none'",
  "base-uri 'self'",
  "form-action 'self'",
];

const cspHeader = cspDirectives.join("; ");

const nextConfig: NextConfig = {
  output: "standalone",
  async headers() {
    return [
      {
        source: "/:path*",
        headers: [
          {
            key: "Content-Security-Policy",
            value: cspHeader,
          },
        ],
      },
    ];
  },
};

export default nextConfig;
