/**
 * Electron Builder afterSign hook for Apple Notarization (notarytool).
 *
 * Authentication: App Store Connect API Key via environment variables:
 *   - APPLE_API_KEY         Path to the AuthKey_XXXXXX.p8 file
 *   - APPLE_API_KEY_ID      App Store Connect API Key ID
 *   - APPLE_API_ISSUER      App Store Connect Issuer UUID
 *
 * Safety & Dev Compatibility:
 *   - Skips on non-macOS builds.
 *   - Skips cleanly when NO credentials are set (local/unsigned dev build).
 *   - Fails closed if credentials are PARTIALLY configured or key file is missing.
 *   - Fails the build if notarization itself fails.
 *   - Never logs secret values or key contents.
 */

const fs = require("fs");
const path = require("path");

exports.default = async function notarizeApp(context) {
  const { electronPlatformName, appOutDir, packager } = context;

  if (electronPlatformName !== "darwin") {
    console.log("[notarize] Skipping: non-macOS target (" + electronPlatformName + ").");
    return { status: "skipped_non_macos" };
  }

  const apiKey = (process.env.APPLE_API_KEY || "").trim();
  const apiKeyId = (process.env.APPLE_API_KEY_ID || "").trim();
  const apiIssuer = (process.env.APPLE_API_ISSUER || "").trim();

  const provided = [apiKey, apiKeyId, apiIssuer].filter(Boolean).length;

  if (provided === 0) {
    console.warn(
      "[notarize] Skipping notarization: no Apple API credentials configured " +
        "(build is NOT signed/notarized for production distribution)."
    );
    return { status: "skipped_no_credentials" };
  }

  if (provided < 3) {
    const missing = [];
    if (!apiKey) missing.push("APPLE_API_KEY");
    if (!apiKeyId) missing.push("APPLE_API_KEY_ID");
    if (!apiIssuer) missing.push("APPLE_API_ISSUER");
    throw new Error(
      "[notarize] Incomplete Apple notarization credentials. Missing: " + missing.join(", ")
    );
  }

  if (!fs.existsSync(apiKey)) {
    throw new Error("[notarize] APPLE_API_KEY file does not exist at the configured path.");
  }

  let notarize;
  try {
    ({ notarize } = require("@electron/notarize"));
  } catch (err) {
    throw new Error(
      "[notarize] @electron/notarize is required when Apple credentials are configured. " +
        "Install it as a devDependency before running a release build."
    );
  }

  const appName = packager.appInfo.productFilename;
  const appPath = path.join(appOutDir, `${appName}.app`);
  const appBundleId = packager.config.appId || "edu.institution.examclient";

  if (!fs.existsSync(appPath)) {
    throw new Error(`[notarize] Packaged application bundle not found: ${appPath}`);
  }

  console.log(`[notarize] Submitting ${appName}.app (${appBundleId}) via notarytool...`);
  await notarize({
    tool: "notarytool",
    appBundleId,
    appPath,
    appleApiKey: apiKey,
    appleApiKeyId: apiKeyId,
    appleApiIssuer: apiIssuer,
  });

  console.log(`[notarize] Notarization succeeded for ${appName}.app.`);
  return { status: "notarized" };
};
