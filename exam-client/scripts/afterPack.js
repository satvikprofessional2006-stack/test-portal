/**
 * Institutional Exam Client — electron-builder afterPack Hook
 *
 * Automatically applies Electron runtime fuses during the production build pipeline.
 * Runs after packaging application files and before final code signing / DMG creation.
 */

const path = require('path');
const { applyFusesToApp } = require('./apply-fuses');

module.exports = async function afterPack(context) {
  const { electronPlatformName, appOutDir, packager } = context;

  console.log(`\n============================================================`);
  console.log(`[afterPack] Executing automated fuse hardening for platform: ${electronPlatformName}`);
  console.log(`============================================================`);

  const ext = electronPlatformName === 'darwin' ? '.app' : '';
  const appPath = path.join(appOutDir, `${packager.appInfo.productFilename}${ext}`);

  try {
    await applyFusesToApp(appPath);
    console.log(`[afterPack] Fuse hardening completed successfully for: ${appPath}`);
    console.log(`============================================================\n`);
  } catch (err) {
    console.error(`[afterPack] FATAL: Fuse hardening failed:`, err);
    throw err;
  }
};
