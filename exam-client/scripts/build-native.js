/**
 * build-native.js
 * Compiles the Objective-C++ Node-API native addon for Apple Automatic Assessment Configuration.
 * Target: macOS (Apple Silicon arm64 / universal).
 *
 * Security Architecture:
 * - Production builds (mac-assessment.node) exclude simulation/testing APIs completely.
 * - Test debug builds (mac-assessment-test.node) are built ONLY when requested for the test suite.
 */

const { execSync } = require('child_process');
const fs = require('fs');
const path = require('path');

const rootDir = path.resolve(__dirname, '..');
const distNativeDir = path.join(rootDir, 'dist-native');
const srcFile = path.join(rootDir, 'src/platform/macos/native/AssessmentBridge.mm');
const prodOutputFile = path.join(distNativeDir, 'mac-assessment.node');
const testOutputFile = path.join(distNativeDir, 'mac-assessment-test.node');

if (process.platform !== 'darwin') {
  console.log('[build-native] Current OS is not macOS. Skipping native AAC compilation.');
  process.exit(0);
}

if (!fs.existsSync(distNativeDir)) {
  fs.mkdirSync(distNativeDir, { recursive: true });
}

// Find node include path
let nodeInclude = '';
const candidatePaths = [
  path.resolve(process.execPath, '../../include/node'),
  '/Users/satvikkesarwani/local/node/include/node',
  '/usr/local/include/node',
  '/opt/homebrew/include/node',
];

for (const p of candidatePaths) {
  if (fs.existsSync(path.join(p, 'node_api.h'))) {
    nodeInclude = p;
    break;
  }
}

if (!nodeInclude) {
  console.warn('[build-native] Could not locate node_api.h in standard paths. Falling back to local node-addon-api headers.');
}

const nodeAddonApiInclude = path.join(rootDir, 'node_modules/node-addon-api');

function compileAddon(outputTarget, extraFlags = []) {
  const compileCmd = [
    'clang++',
    '-O2',
    '-std=c++20',
    '-fobjc-arc',
    '-dynamiclib',
    '-undefined dynamic_lookup',
    nodeInclude ? `-I"${nodeInclude}"` : '',
    `-I"${nodeAddonApiInclude}"`,
    '-framework Foundation',
    '-framework AutomaticAssessmentConfiguration',
    '-framework AppKit',
    '-framework Security',
    '-framework IOKit',
    ...extraFlags,
    `"${srcFile}"`,
    `-o "${outputTarget}"`,
  ].filter(Boolean).join(' ');

  execSync(compileCmd, { stdio: 'inherit' });
  const stat = fs.statSync(outputTarget);
  console.log(`[build-native] Compiled: ${path.basename(outputTarget)} (${stat.size} bytes).`);
}

const buildAll = process.argv.includes('--all') || process.argv.includes('--with-test');

console.log('[build-native] Compiling PRODUCTION macOS Automatic Assessment Configuration addon (simulation stripped)...');
compileAddon(prodOutputFile, []);

if (buildAll) {
  console.log('[build-native] Compiling TEST DEBUG macOS Automatic Assessment Configuration addon (with simulation)...');
  compileAddon(testOutputFile, ['-DAAC_ENABLE_TEST_SIMULATION=1']);
}
