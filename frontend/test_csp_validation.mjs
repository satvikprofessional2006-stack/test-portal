import fs from 'node:fs';
import path from 'node:path';
import assert from 'node:assert';

const configPath = path.resolve('next.config.ts');
const content = fs.readFileSync(configPath, 'utf8');

// Verify mandatory CSP directives are declared in next.config.ts
console.log('Auditing frontend next.config.ts CSP configuration...');

assert(content.includes("default-src 'self'"), "Missing default-src 'self'");
assert(content.includes("https://cdn.jsdelivr.net"), "Missing cdn.jsdelivr.net for Monaco editor assets");
assert(content.includes("'unsafe-eval'"), "Missing unsafe-eval required for Monaco worker evaluation");
assert(content.includes("'unsafe-inline'"), "Missing unsafe-inline required for Next.js App Router and dynamic styles");
assert(content.includes("worker-src 'self' blob:"), "Missing worker-src blob: for Monaco editor web workers");
assert(content.includes("frame-src 'self'"), "Missing frame-src 'self' required for live Django preview iframe");
assert(content.includes("frame-ancestors 'self'"), "Missing frame-ancestors 'self' to block external framing");
assert(content.includes("object-src 'none'"), "Missing object-src 'none'");
assert(content.includes("base-uri 'self'"), "Missing base-uri 'self'");

console.log('✅ Frontend next.config.ts CSP passes all architectural and security requirements.');
