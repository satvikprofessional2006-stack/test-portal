"use strict";
var __importDefault = (this && this.__importDefault) || function (mod) {
    return (mod && mod.__esModule) ? mod : { "default": mod };
};
Object.defineProperty(exports, "__esModule", { value: true });
const electron_1 = require("electron");
const path_1 = __importDefault(require("path"));
const platform_1 = require("../platform");
const nativeAssessment_1 = require("../platform/macos/nativeAssessment");
const shortcuts_1 = require("./shortcuts");
// ─── Single-Instance Lock Enforcement ─────────────────────────────────────────
// Acquire lock before creating any windows, registering global handlers, or initializing AAC
const gotSingleInstanceLock = electron_1.app.requestSingleInstanceLock();
if (!gotSingleInstanceLock) {
    console.warn('[Security] Another instance of Institutional Exam Client is already running. Exiting secondary process immediately.');
    // Secondary instance exits immediately; primary instance remains authoritative
    electron_1.app.quit();
}
else {
    let mainWindow = null;
    let watchdogInterval = null;
    const lockdownProvider = (0, platform_1.getPlatformLockdownProvider)();
    const isDev = process.env.NODE_ENV === 'development' || !electron_1.app.isPackaged;
    const BACKEND_URL = process.env.VITE_BACKEND_URL || 'http://127.0.0.1:8000';
    // ─── Deep-Link Protocol Client Registration (P5) ─────────────────────────────
    if (process.defaultApp) {
        if (process.argv.length >= 2) {
            electron_1.app.setAsDefaultProtocolClient('examportal', process.execPath, [path_1.default.resolve(process.argv[1])]);
        }
    }
    else {
        electron_1.app.setAsDefaultProtocolClient('examportal');
    }
    let pendingLaunchData = null;
    function parseDeepLinkUrl(rawUrl) {
        try {
            if (!rawUrl || !rawUrl.startsWith('examportal://'))
                return null;
            const urlObj = new URL(rawUrl);
            const pathParts = urlObj.pathname.replace(/^\/+/, '').split('/');
            let examId = '';
            if (urlObj.hostname === 'protected-exam' || urlObj.hostname === 'exam') {
                examId = pathParts[0] || '';
            }
            else if (pathParts[0] === 'protected-exam' || pathParts[0] === 'exam') {
                examId = pathParts[1] || '';
            }
            else {
                examId = urlObj.hostname || pathParts[0] || '';
            }
            const ticket = urlObj.searchParams.get('ticket') || '';
            const server = urlObj.searchParams.get('server') || '';
            return {
                examId,
                ticket,
                server,
                rawUrl,
            };
        }
        catch (err) {
            console.error('[DeepLink] Failed to parse URL:', rawUrl, err);
            return null;
        }
    }
    function handleDeepLinkUrl(rawUrl) {
        const data = parseDeepLinkUrl(rawUrl);
        if (!data)
            return;
        console.log('[DeepLink] Received launch context for exam ID:', data.examId);
        pendingLaunchData = data;
        if (mainWindow && !mainWindow.isDestroyed()) {
            mainWindow.webContents.send('exam:launch-deep-link', data);
            if (mainWindow.isMinimized())
                mainWindow.restore();
            mainWindow.show();
            mainWindow.focus();
        }
    }
    // macOS protocol invocation listener
    electron_1.app.on('open-url', (event, url) => {
        event.preventDefault();
        handleDeepLinkUrl(url);
    });
    // Audit startup arguments against unauthorized debugging flags in production
    const cliAudit = (0, shortcuts_1.auditStartupArguments)(process.argv, !isDev);
    if (!cliAudit.safe) {
        console.error(`[Security] Unauthorized debugging argument detected in production environment: ${cliAudit.prohibitedFound}. Exiting immediately.`);
        electron_1.app.quit();
    }
    // Check initial process argv for protocol invocation on launch
    const startupUrl = process.argv.find((arg) => typeof arg === 'string' && arg.startsWith('examportal://'));
    if (startupUrl) {
        handleDeepLinkUrl(startupUrl);
    }
    function createWindow() {
        mainWindow = new electron_1.BrowserWindow({
            width: 1400,
            height: 900,
            minWidth: 1024,
            minHeight: 700,
            frame: true,
            show: false,
            backgroundColor: '#020617', // slate-950
            webPreferences: {
                preload: path_1.default.join(__dirname, '../preload/index.js'),
                contextIsolation: true,
                nodeIntegration: false,
                devTools: isDev,
                sandbox: false,
            },
        });
        // Remove default menu in production
        if (!isDev) {
            electron_1.Menu.setApplicationMenu(null);
        }
        // Hardware screen capture protection
        mainWindow.setContentProtection(true);
        // Prevent opening new tabs/windows
        mainWindow.webContents.setWindowOpenHandler(() => {
            return { action: 'deny' };
        });
        // Restrict navigation: allow only local app and backend
        mainWindow.webContents.on('will-navigate', (event, navigationUrl) => {
            try {
                const parsed = new URL(navigationUrl);
                const isLocal = parsed.hostname === 'localhost' ||
                    parsed.hostname === '127.0.0.1' ||
                    parsed.protocol === 'file:';
                if (!isLocal) {
                    event.preventDefault();
                    console.warn(`[Security] Blocked unauthorized navigation to: ${navigationUrl}`);
                }
            }
            catch {
                event.preventDefault();
            }
        });
        // ─── Context Menu & Developer Shortcut Hardening (Step 5) ─────────────────────
        // Suppress native Chromium context menu in production or during active exam lockdown
        mainWindow.webContents.on('context-menu', (event) => {
            if (!isDev || isLockdownActive) {
                event.preventDefault();
            }
        });
        // Block developer inspection shortcuts (DevTools, Inspect, Console, Source, Reload)
        mainWindow.webContents.on('before-input-event', (event, input) => {
            if ((!isDev || isLockdownActive) && (0, shortcuts_1.isDeveloperShortcut)(input)) {
                event.preventDefault();
            }
        });
        // Load URL or static file
        if (isDev) {
            const devServerUrl = process.env.VITE_DEV_SERVER_URL || 'http://localhost:5173';
            mainWindow.loadURL(devServerUrl);
        }
        else {
            mainWindow.loadFile(path_1.default.join(__dirname, '../../dist/index.html'));
        }
        mainWindow.once('ready-to-show', () => {
            mainWindow?.show();
            if (pendingLaunchData && mainWindow && !mainWindow.isDestroyed()) {
                mainWindow.webContents.send('exam:launch-deep-link', pendingLaunchData);
            }
        });
        // Continuous Lockdown Integrity Listeners
        mainWindow.on('minimize', (e) => {
            if (isLockdownActive) {
                e.preventDefault();
                mainWindow?.restore();
                mainWindow?.focus();
                notifyLockdownLoss('Exam window minimize attempt detected and blocked.');
            }
        });
        mainWindow.on('leave-full-screen', () => {
            if (isLockdownActive && mainWindow && !mainWindow.isDestroyed()) {
                mainWindow.setFullScreen(true);
                mainWindow.setKiosk(true);
                notifyLockdownLoss('Fullscreen mode was exited. Lockdown container re-asserted.');
            }
        });
        mainWindow.on('blur', () => {
            if (isLockdownActive && mainWindow && !mainWindow.isDestroyed()) {
                setTimeout(() => {
                    if (isLockdownActive && mainWindow && !mainWindow.isDestroyed() && !mainWindow.isFocused()) {
                        mainWindow.setAlwaysOnTop(true, 'screen-saver');
                        mainWindow.focus();
                        notifyLockdownLoss('Focus transferred away from exam application.');
                    }
                }, 300);
            }
        });
        mainWindow.on('focus', () => {
            if (isLockdownActive) {
                notifyLockdownRestored();
            }
        });
        mainWindow.webContents.on('render-process-gone', (_event, details) => {
            console.error('[Security] Render process gone:', details);
            if (isLockdownActive) {
                notifyLockdownLoss(`Renderer process terminated unexpectedly (${details.reason})`);
            }
        });
        mainWindow.on('closed', () => {
            mainWindow = null;
            isLockdownActive = false;
            if (watchdogInterval)
                clearInterval(watchdogInterval);
            if (integrityInterval)
                clearInterval(integrityInterval);
        });
        // Setup display change listener
        setupDisplayWatchdog();
        // Setup power/sleep change listener
        setupPowerWatchdog();
        // Setup prohibited process watchdog
        setupProcessWatchdog();
        // Setup continuous integrity watchdog
        setupIntegrityWatchdog();
    }
    let isLockdownActive = false;
    let integrityInterval = null;
    function notifyLockdownLoss(reason) {
        if (mainWindow && !mainWindow.isDestroyed()) {
            mainWindow.webContents.send('exam:lockdown-loss', {
                timestamp: new Date().toISOString(),
                reason,
            });
        }
    }
    function notifyLockdownRestored() {
        if (mainWindow && !mainWindow.isDestroyed()) {
            mainWindow.webContents.send('exam:lockdown-restored', {
                timestamp: new Date().toISOString(),
            });
        }
    }
    function setupDisplayWatchdog() {
        const checkDisplays = async () => {
            const result = await lockdownProvider.enforceSingleDisplay();
            if (mainWindow && !mainWindow.isDestroyed()) {
                mainWindow.webContents.send('exam:display-changed', result);
            }
        };
        electron_1.screen.on('display-added', checkDisplays);
        electron_1.screen.on('display-removed', checkDisplays);
        electron_1.screen.on('display-metrics-changed', checkDisplays);
    }
    function setupPowerWatchdog() {
        electron_1.powerMonitor.on('suspend', () => {
            if (isLockdownActive) {
                notifyLockdownLoss('System sleep/suspend detected.');
            }
        });
        electron_1.powerMonitor.on('resume', () => {
            if (isLockdownActive) {
                notifyLockdownLoss('System resumed from sleep. Re-verifying lockdown.');
            }
        });
        electron_1.powerMonitor.on('lock-screen', () => {
            if (isLockdownActive) {
                notifyLockdownLoss('System lock screen event detected.');
            }
        });
    }
    function setupProcessWatchdog() {
        watchdogInterval = setInterval(async () => {
            try {
                const procResult = await lockdownProvider.checkProhibitedProcesses();
                if (procResult.prohibitedDetected && mainWindow && !mainWindow.isDestroyed()) {
                    mainWindow.webContents.send('exam:prohibited-process', procResult);
                }
            }
            catch { }
        }, 8000);
    }
    function setupIntegrityWatchdog() {
        integrityInterval = setInterval(() => {
            if (!isLockdownActive || !mainWindow || mainWindow.isDestroyed())
                return;
            const isKiosk = mainWindow.isKiosk();
            const isFullScreen = mainWindow.isFullScreen();
            const isAlwaysOnTop = mainWindow.isAlwaysOnTop();
            if (!isKiosk || !isFullScreen || !isAlwaysOnTop) {
                mainWindow.setAlwaysOnTop(true, 'screen-saver');
                mainWindow.setKiosk(true);
                mainWindow.setFullScreen(true);
                mainWindow.focus();
                notifyLockdownLoss('Lockdown status check failed. Container settings automatically restored.');
            }
        }, 3000);
    }
    // Setup native assessment listener
    nativeAssessment_1.nativeAssessment.on('assessment-event', (event) => {
        if (mainWindow && !mainWindow.isDestroyed()) {
            mainWindow.webContents.send('exam:native-assessment-event', event);
        }
        if (event.type === 'interrupted' || event.type === 'failedToBegin') {
            notifyLockdownLoss(`Native OS Assessment issue: ${event.type} (${event.error || 'code ' + event.errorCode})`);
        }
    });
    // ─── IPC Handlers ─────────────────────────────────────────────────────────────
    electron_1.ipcMain.handle('exam:get-platform', () => {
        return {
            platform: process.platform,
            providerName: lockdownProvider.platformName,
            backendUrl: BACKEND_URL,
            isDev,
        };
    });
    electron_1.ipcMain.handle('exam:get-displays', async () => {
        return await lockdownProvider.enforceSingleDisplay();
    });
    electron_1.ipcMain.handle('exam:check-processes', async () => {
        return await lockdownProvider.checkProhibitedProcesses();
    });
    electron_1.ipcMain.handle('exam:enter-lockdown', async () => {
        if (!mainWindow)
            return false;
        const ok = await lockdownProvider.enterLockdown(mainWindow);
        if (ok) {
            isLockdownActive = true;
            notifyLockdownRestored();
        }
        return ok;
    });
    electron_1.ipcMain.handle('exam:exit-lockdown', async () => {
        if (!mainWindow)
            return false;
        isLockdownActive = false;
        return await lockdownProvider.exitLockdown(mainWindow);
    });
    electron_1.ipcMain.handle('exam:get-lockdown-status', async () => {
        return await lockdownProvider.getStatus();
    });
    electron_1.ipcMain.handle('exam:get-native-assessment-status', () => {
        return nativeAssessment_1.nativeAssessment.getStatus();
    });
    electron_1.ipcMain.handle('exam:create-lockdown-attestation', async (_event, challenge) => {
        const displayResult = await lockdownProvider.enforceSingleDisplay();
        const nativeStatus = nativeAssessment_1.nativeAssessment.getStatus();
        // Generate native cryptographic attestation directly from the native addon
        const nativeAttestResult = nativeAssessment_1.nativeAssessment.createAttestation(challenge);
        return {
            challenge,
            native_attestation: nativeAttestResult.success ? {
                signature: nativeAttestResult.signature,
                public_key: nativeAttestResult.publicKey,
                device_id: nativeAttestResult.deviceId,
                key_id: nativeAttestResult.keyId,
                canonical_message: nativeAttestResult.canonicalMessage,
                timestamp: nativeAttestResult.timestamp,
                client_id: nativeAttestResult.clientId,
                native_state: nativeAttestResult.nativeState,
                is_active: nativeAttestResult.isActive,
                is_secure_enclave: nativeAttestResult.isSecureEnclave,
                is_hardware_backed: nativeAttestResult.isHardwareBacked,
            } : null,
            native_status: {
                isAvailable: nativeStatus.isAvailable,
                available: nativeStatus.isAvailable,
                isActive: nativeStatus.isActive,
                active: nativeStatus.isActive,
                state: nativeStatus.state,
                last_error: nativeAttestResult.success ? (nativeStatus.lastError || null) : (nativeAttestResult.error || 'Failed to generate cryptographic attestation'),
            },
            displays: {
                allowed: displayResult.passed,
                passed: displayResult.passed,
                count: displayResult.displays ? displayResult.displays.length : 1,
            },
            client_timestamp: new Date().toISOString(),
        };
    });
    electron_1.ipcMain.handle('exam:get-pending-launch', () => {
        return pendingLaunchData;
    });
    electron_1.ipcMain.handle('exam:admin-override-exit', async () => {
        isLockdownActive = false;
        if (mainWindow) {
            await lockdownProvider.exitLockdown(mainWindow);
        }
        nativeAssessment_1.nativeAssessment.shutdown();
        electron_1.app.quit();
        return true;
    });
    // ─── Secondary Instance Interception ─────────────────────────────────────────
    electron_1.app.on('second-instance', (_event, commandLine, _workingDirectory) => {
        console.warn('[Security] Secondary launch attempt detected. Focusing authoritative primary exam instance.');
        const deepLinkArg = commandLine?.find((arg) => typeof arg === 'string' && arg.startsWith('examportal://'));
        if (deepLinkArg) {
            handleDeepLinkUrl(deepLinkArg);
        }
        if (mainWindow && !mainWindow.isDestroyed()) {
            if (mainWindow.isMinimized()) {
                mainWindow.restore();
            }
            if (isLockdownActive) {
                mainWindow.setAlwaysOnTop(true, 'screen-saver');
                mainWindow.setKiosk(true);
                mainWindow.setFullScreen(true);
            }
            mainWindow.show();
            mainWindow.focus();
            mainWindow.webContents.send('exam:duplicate-instance-attempt', {
                timestamp: new Date().toISOString(),
                isLockdownActive,
            });
        }
    });
    // ─── Global WebContents Defense Enforcement ───────────────────────────────────
    // Ensure all current and dynamically created renderer webContents adhere to
    // context-menu suppression, developer shortcut hardening, and window open denial
    electron_1.app.on('web-contents-created', (_event, contents) => {
        contents.on('context-menu', (event) => {
            if (!isDev || isLockdownActive) {
                event.preventDefault();
            }
        });
        contents.on('before-input-event', (event, input) => {
            if ((!isDev || isLockdownActive) && (0, shortcuts_1.isDeveloperShortcut)(input)) {
                event.preventDefault();
            }
        });
        contents.setWindowOpenHandler(() => ({ action: 'deny' }));
    });
    // App Lifecycle for authoritative primary instance
    electron_1.app.whenReady().then(createWindow);
    electron_1.app.on('window-all-closed', () => {
        if (process.platform !== 'darwin') {
            electron_1.app.quit();
        }
    });
    electron_1.app.on('activate', () => {
        if (electron_1.BrowserWindow.getAllWindows().length === 0) {
            createWindow();
        }
    });
    electron_1.app.on('will-quit', async () => {
        if (mainWindow) {
            await lockdownProvider.restoreSystemShortcuts();
        }
        nativeAssessment_1.nativeAssessment.shutdown();
    });
}
