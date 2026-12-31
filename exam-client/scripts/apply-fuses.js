/**
 * Institutional Exam Client — Electron Runtime Fuse Hardening
 *
 * Implements binary-level runtime fuse configuration using @electron/fuses.
 * NOTE: This is binary/runtime hardening and operates as defense-in-depth;
 * it does NOT replace Apple AAC OS lockdown or Secure Enclave attestation.
 */

const path = require('path');
const { flipFuses, FuseVersion, FuseV1Options, getCurrentFuseWire } = require('@electron/fuses');

/**
 * Hardened production fuse configuration specification:
 * - RunAsNode: FALSE (Disables ELECTRON_RUN_AS_NODE environment variable)
 * - EnableNodeCliInspectArguments: FALSE (Disables --inspect, --inspect-brk, --inspect-port)
 * - EnableNodeOptionsEnvironmentVariable: FALSE (Disables NODE_OPTIONS code injection)
 * - OnlyLoadAppFromAsar: TRUE (Forces Electron to only load from app.asar)
 * - EnableEmbeddedAsarIntegrityValidation: TRUE (Verifies ASAR sha256 checksum)
 */
const PRODUCTION_FUSE_CONFIG = {
  version: FuseVersion.V1,
  resetAdHocDarwinSignature: true,
  [FuseV1Options.RunAsNode]: false,
  [FuseV1Options.EnableNodeCliInspectArguments]: false,
  [FuseV1Options.EnableNodeOptionsEnvironmentVariable]: false,
  [FuseV1Options.OnlyLoadAppFromAsar]: true,
  [FuseV1Options.EnableEmbeddedAsarIntegrityValidation]: true,
};

async function applyFusesToApp(appPath) {
  console.log(`[Fuses] Applying production runtime fuses to target: ${appPath}`);

  await flipFuses(appPath, PRODUCTION_FUSE_CONFIG);

  const wire = await getCurrentFuseWire(appPath);
  console.log('[Fuses] Fuse wire successfully verified on binary:', wire);

  // Validate critical invariants
  if (wire[FuseV1Options.RunAsNode] !== 48) {
    throw new Error('Fuse verification failed: RunAsNode is not disabled (expected byte 48)');
  }
  if (wire[FuseV1Options.EnableNodeCliInspectArguments] !== 48) {
    throw new Error('Fuse verification failed: EnableNodeCliInspectArguments is not disabled (expected byte 48)');
  }
  if (wire[FuseV1Options.EnableNodeOptionsEnvironmentVariable] !== 48) {
    throw new Error('Fuse verification failed: EnableNodeOptionsEnvironmentVariable is not disabled (expected byte 48)');
  }
  if (wire[FuseV1Options.OnlyLoadAppFromAsar] !== 49) {
    throw new Error('Fuse verification failed: OnlyLoadAppFromAsar is not enabled (expected byte 49)');
  }
  if (wire[FuseV1Options.EnableEmbeddedAsarIntegrityValidation] !== 49) {
    throw new Error('Fuse verification failed: EnableEmbeddedAsarIntegrityValidation is not enabled (expected byte 49)');
  }

  return wire;
}

module.exports = {
  PRODUCTION_FUSE_CONFIG,
  applyFusesToApp,
  FuseV1Options,
  getCurrentFuseWire,
};

if (require.main === module) {
  const target = process.argv[2] || path.resolve('release/mac-arm64/Institutional Exam Client.app');
  applyFusesToApp(target)
    .then(() => {
      console.log('[Fuses] Standalone fuse verification completed successfully.');
      process.exit(0);
    })
    .catch((err) => {
      console.error('[Fuses] Error applying fuses:', err);
      process.exit(1);
    });
}
