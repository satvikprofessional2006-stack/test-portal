#!/usr/bin/env node
/**
 * DHRONA Exam Client — Read-Only macOS Release Verification Script.
 *
 * Verifies:
 *   1. Application bundle existence, executable, bundle ID, and arm64 architecture
 *   2. Main app signature & nested mac-assessment.node signature (distinguishes ad-hoc vs Developer ID)
 *   3. Embedded entitlements (AAC, keychain-access-groups, Hardened Runtime exceptions)
 *   4. Hardened Runtime flag on signed binary
 *   5. Notarization ticket (xcrun stapler validate)
 *   6. Gatekeeper assessment (spctl --assess)
 *
 * Never modifies binaries, never signs, never invokes notarization.
 */

const fs = require("fs");
const path = require("path");
const { spawnSync } = require("child_process");

const rootDir = path.resolve(__dirname, "..");
const config = JSON.parse(fs.readFileSync(path.join(rootDir, "electron-builder.json"), "utf8"));
const expectedBundleId = config.appId || "edu.institution.examclient";
const defaultAppPath = path.join(rootDir, config.directories?.output || "release", "mac-arm64", `${config.productName}.app`);
const appPath = process.argv[2] ? path.resolve(process.argv[2]) : defaultAppPath;

const results = [];
function record(check, status, detail) {
  results.push({ check, status, detail });
  console.log(`[${status.padEnd(14)}] ${check}: ${detail}`);
}

function run(cmd, args) {
  const res = spawnSync(cmd, args, { encoding: "utf8" });
  const combined = ((res.stdout || "") + "\n" + (res.stderr || "")).trim();
  return { ok: res.status === 0, out: combined };
}

console.log(`=== DHRONA macOS Release Verification ===`);
console.log(`Target: ${appPath}\n`);

// 1. App bundle existence
if (!fs.existsSync(appPath)) {
  record("App bundle", "FAIL", `Not found at ${appPath}`);
  process.exit(1);
}
record("App bundle", "PASS", "Exists");

// 2. Bundle identifier
const infoPlist = path.join(appPath, "Contents", "Info.plist");
const bidRes = run("defaults", ["read", infoPlist, "CFBundleIdentifier"]);
const actualBid = bidRes.out.trim();
if (bidRes.ok && actualBid === expectedBundleId) {
  record("Bundle ID", "PASS", actualBid);
} else {
  record("Bundle ID", "FAIL", `Expected ${expectedBundleId}, got ${actualBid || "unreadable"}`);
}

// 3. Executable & architecture
const execNameRes = run("defaults", ["read", infoPlist, "CFBundleExecutable"]);
const execPath = path.join(appPath, "Contents", "MacOS", execNameRes.out.trim());
if (fs.existsSync(execPath)) {
  const fileRes = run("file", [execPath]);
  const hasArm64 = fileRes.out.includes("arm64");
  record("Executable", "PASS", path.basename(execPath));
  record("Architecture", hasArm64 ? "PASS" : "FAIL", hasArm64 ? "Includes arm64" : fileRes.out.trim());
} else {
  record("Executable", "FAIL", `Missing ${execPath}`);
}

// 4. Native addon presence & signature
const addonCandidates = [
  path.join(appPath, "Contents", "Resources", "app.asar.unpacked", "dist-native", "mac-assessment.node"),
  path.join(rootDir, "dist-native", "mac-assessment.node"),
];
const addonPath = addonCandidates.find((p) => fs.existsSync(p));
if (!addonPath) {
  record("Native addon", "FAIL", "mac-assessment.node not found");
} else {
  const sig = run("codesign", ["-dv", addonPath]);
  const isAdhoc = sig.out.includes("Signature=adhoc") || sig.out.includes("TeamIdentifier=not set");
  record(
    "Native addon sig",
    isAdhoc ? "BLOCKED" : sig.ok ? "PASS" : "FAIL",
    isAdhoc ? `ad-hoc signed (${path.relative(rootDir, addonPath)}) — requires Developer ID` : sig.out.split("\n")[0]
  );
}

// 5. Main app signature & Hardened Runtime
const appSig = run("codesign", ["-dv", appPath]);
const isAppAdhoc = appSig.out.includes("Signature=adhoc") || appSig.out.includes("TeamIdentifier=not set");
const hasHardenedRuntime = appSig.out.includes("flags=") && appSig.out.includes("runtime");
record(
  "Main app signature",
  isAppAdhoc ? "BLOCKED" : appSig.ok ? "PASS" : "FAIL",
  isAppAdhoc ? "ad-hoc signed (local dev build — NOT production-signed)" : "Developer ID signature detected"
);
record(
  "Hardened Runtime",
  hasHardenedRuntime ? "PASS" : "BLOCKED",
  hasHardenedRuntime ? "Enabled on signed binary" : "Not active on ad-hoc build (configured in electron-builder.json)"
);

// 6. Embedded entitlements
const entRes = run("codesign", ["-d", "--entitlements", "-", appPath]);
const hasAAC = entRes.out.includes("com.apple.developer.automatic-assessment-configuration");
const hasKeychain = entRes.out.includes("keychain-access-groups");
record(
  "AAC entitlement",
  hasAAC && !isAppAdhoc ? "PASS" : "BLOCKED",
  hasAAC
    ? isAppAdhoc
      ? "Declared in plist/ad-hoc only — NOT Apple-provisioned"
      : "Embedded in signed app"
    : "Not embedded in local binary (declared in build/entitlements.mac.production.plist)"
);
record(
  "Keychain group",
  hasKeychain && !isAppAdhoc ? "PASS" : "BLOCKED",
  hasKeychain ? (isAppAdhoc ? "Ad-hoc only — requires Team ID profile" : "Embedded") : "Not embedded in local binary"
);

// 7. Notarization ticket (stapler)
const stapleRes = run("xcrun", ["stapler", "validate", appPath]);
record(
  "Notarization",
  stapleRes.ok ? "PASS" : "BLOCKED",
  stapleRes.ok ? "Ticket validated" : "Not notarized / no stapled ticket"
);

// 8. Gatekeeper assessment (spctl)
const spctlRes = run("spctl", ["--assess", "--type", "execute", "--verbose=2", appPath]);
record(
  "Gatekeeper",
  spctlRes.ok ? "PASS" : "BLOCKED",
  spctlRes.ok ? "Accepted by Gatekeeper" : "Rejected (expected for unsigned/ad-hoc local build)"
);

// Summary verdict
const hasFail = results.some((r) => r.status === "FAIL");
const hasBlocked = results.some((r) => r.status === "BLOCKED");
console.log("\n=== Overall Classification ===");
if (hasFail) {
  console.log("VERDICT: FAIL (structural/packaging error detected)");
  process.exit(1);
} else if (hasBlocked) {
  console.log("VERDICT: LOCAL_DEV_BUILD (NOT production-ready — Apple signing/notarization/AAC pending)");
  process.exit(0);
} else {
  console.log("VERDICT: PRODUCTION_CANDIDATE (signed, notarized, and ready for physical Mac validation)");
  process.exit(0);
}
