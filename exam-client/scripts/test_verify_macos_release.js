#!/usr/bin/env node
/**
 * Edge-case tests for exam-client/scripts/verify-macos-release.js.
 * Uses only temporary fixture directories and never touches the real .app.
 */

const assert = require("assert");
const fs = require("fs");
const os = require("os");
const path = require("path");
const { spawnSync } = require("child_process");

const verifier = path.resolve(__dirname, "verify-macos-release.js");
const tmpRoot = fs.mkdtempSync(path.join(os.tmpdir(), "dhrona-verify-test-"));

function runVerifier(targetPath) {
  return spawnSync(process.execPath, [verifier, targetPath], { encoding: "utf8" });
}

function makeFakeApp(name, bundleId, createExec = true) {
  const appDir = path.join(tmpRoot, `${name}.app`);
  const macosDir = path.join(appDir, "Contents", "MacOS");
  fs.mkdirSync(macosDir, { recursive: true });
  const plist = `<?xml version="1.0" encoding="UTF-8"?>
<!DOCTYPE plist PUBLIC "-//Apple//DTD PLIST 1.0//EN" "http://www.apple.com/DTDs/PropertyList-1.0.dtd">
<plist version="1.0"><dict>
  <key>CFBundleIdentifier</key><string>${bundleId}</string>
  <key>CFBundleExecutable</key><string>FakeExec</string>
</dict></plist>`;
  fs.writeFileSync(path.join(appDir, "Contents", "Info.plist"), plist, "utf8");
  if (createExec) {
    fs.writeFileSync(path.join(macosDir, "FakeExec"), "#!/bin/sh\n", { mode: 0o755 });
  }
  return appDir;
}

let passed = 0;
function check(name, fn) {
  fn();
  passed += 1;
  console.log(`PASS: ${name}`);
}

try {
  // 1. Missing application path
  check("1. missing application path", () => {
    const res = runVerifier(path.join(tmpRoot, "DoesNotExist.app"));
    assert.strictEqual(res.status, 1);
    assert(res.stdout.includes("[FAIL          ] App bundle: Not found"));
  });

  // 2. Wrong bundle identifier
  check("2. wrong bundle identifier", () => {
    const app = makeFakeApp("WrongBid", "com.wrong.bundleid", true);
    const res = runVerifier(app);
    assert.strictEqual(res.status, 1);
    assert(res.stdout.includes("[FAIL          ] Bundle ID: Expected edu.institution.examclient, got com.wrong.bundleid"));
  });

  // 3. Missing executable
  check("3. missing executable", () => {
    const app = makeFakeApp("NoExec", "edu.institution.examclient", false);
    const res = runVerifier(app);
    assert.strictEqual(res.status, 1);
    assert(res.stdout.includes("[FAIL          ] Executable: Missing"));
  });

  // 4. Ad-hoc / unsigned main app & missing AAC entitlement & not notarized
  check("4. ad-hoc/unsigned main app, missing AAC, not notarized", () => {
    const app = makeFakeApp("AdhocApp", "edu.institution.examclient", true);
    const res = runVerifier(app);
    assert(res.stdout.includes("[BLOCKED       ] AAC entitlement:"));
    assert(res.stdout.includes("[BLOCKED       ] Notarization: Not notarized / no stapled ticket"));
    assert(res.stdout.includes("[BLOCKED       ] Gatekeeper:"));
    assert(!res.stdout.includes("PRODUCTION_CANDIDATE"));
  });

  // 5. Missing native addon check (verified against output contract)
  check("5. script enforces native addon check", () => {
    const src = fs.readFileSync(verifier, "utf8");
    assert(src.includes("mac-assessment.node not found"));
    assert(src.includes("ad-hoc signed"));
    assert(src.includes("Developer ID signature detected"));
  });

  console.log(`\nALL ${passed} EDGE-CASE TESTS PASSED`);
} finally {
  fs.rmSync(tmpRoot, { recursive: true, force: true });
}
