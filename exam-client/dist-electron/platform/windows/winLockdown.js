"use strict";
Object.defineProperty(exports, "__esModule", { value: true });
exports.WindowsLockdownProvider = void 0;
const electron_1 = require("electron");
const child_process_1 = require("child_process");
const util_1 = require("util");
const execAsync = (0, util_1.promisify)(child_process_1.exec);
const PROHIBITED_APPS_WIN = [
    'discord.exe',
    'slack.exe',
    'teams.exe',
    'zoom.exe',
    'obs64.exe',
    'obs32.exe',
    'teamviewer.exe',
    'anydesk.exe',
    'chrome.exe',
    'msedge.exe',
    'firefox.exe',
    'brave.exe',
    'snippingtool.exe',
    'screentogif.exe',
    'taskmgr.exe',
    'telegram.exe',
    'whatsapp.exe',
    'skype.exe',
    'code.exe',
    'chatgpt.exe',
    'sublime_text.exe',
    'notepad++.exe',
    'mstsc.exe',
];
class WindowsLockdownProvider {
    platformName = 'Windows';
    isLocked = false;
    registeredShortcuts = [];
    async enterLockdown(window) {
        try {
            if (!window || window.isDestroyed())
                return false;
            // 1. Exclusive fullscreen & kiosk (covers taskbar)
            window.setKiosk(true);
            window.setAlwaysOnTop(true, 'screen-saver');
            window.setFullScreen(true);
            // 2. Hardware screen protection (SetWindowDisplayAffinity WDA_EXCLUDEFROMCAPTURE)
            window.setContentProtection(true);
            // 3. Disable OS shortcuts
            await this.disableSystemShortcuts();
            this.isLocked = true;
            return true;
        }
        catch (err) {
            console.error('[WindowsLockdown] Failed to enter lockdown:', err);
            return false;
        }
    }
    async exitLockdown(window) {
        try {
            if (window && !window.isDestroyed()) {
                window.setContentProtection(false);
                window.setAlwaysOnTop(false);
                window.setKiosk(false);
                window.setFullScreen(false);
            }
            await this.restoreSystemShortcuts();
            this.isLocked = false;
            return true;
        }
        catch (err) {
            console.error('[WindowsLockdown] Failed to exit lockdown:', err);
            return false;
        }
    }
    async enforceSingleDisplay() {
        const allDisplays = electron_1.screen.getAllDisplays();
        const displays = allDisplays.map((d, index) => ({
            id: d.id,
            label: d.label || `Display ${index + 1}`,
            bounds: d.bounds,
            isPrimary: d.bounds.x === 0 && d.bounds.y === 0,
            internal: d.internal || false,
        }));
        return {
            passed: displays.length === 1,
            count: displays.length,
            displays,
        };
    }
    async checkProhibitedProcesses() {
        try {
            // Query Windows processes via tasklist
            const { stdout } = await execAsync('tasklist /FO CSV /NH');
            const lines = stdout.toLowerCase().split('\n');
            const detected = [];
            for (const line of lines) {
                for (const app of PROHIBITED_APPS_WIN) {
                    if (line.includes(`"${app}"`)) {
                        if (!detected.includes(app)) {
                            detected.push(app);
                        }
                    }
                }
            }
            return {
                prohibitedDetected: detected.length > 0,
                prohibitedProcesses: detected,
                totalChecked: lines.length,
                scanTimestamp: new Date().toISOString(),
            };
        }
        catch (err) {
            console.warn('[WindowsLockdown] Process check warning:', err);
            return {
                prohibitedDetected: false,
                prohibitedProcesses: [],
                totalChecked: 0,
                scanTimestamp: new Date().toISOString(),
            };
        }
    }
    async enableScreenProtection(window) {
        if (window && !window.isDestroyed()) {
            window.setContentProtection(true);
            return true;
        }
        return false;
    }
    async disableSystemShortcuts() {
        // Intercept Windows shortcuts
        const shortcutsToBlock = [
            'Alt+Tab',
            'Alt+F4',
            'Alt+Space',
            'Ctrl+Shift+Esc',
            'PrintScreen',
            'Super+D',
            'Super+E',
            'Super+R',
            'Super+Tab',
        ];
        for (const shortcut of shortcutsToBlock) {
            try {
                const success = electron_1.globalShortcut.register(shortcut, () => {
                    // Swallowed shortcut
                });
                if (success) {
                    this.registeredShortcuts.push(shortcut);
                }
            }
            catch { }
        }
    }
    async restoreSystemShortcuts() {
        for (const shortcut of this.registeredShortcuts) {
            try {
                electron_1.globalShortcut.unregister(shortcut);
            }
            catch { }
        }
        this.registeredShortcuts = [];
    }
    async getStatus() {
        const disp = await this.enforceSingleDisplay();
        const proc = await this.checkProhibitedProcesses();
        return {
            isLockedDown: this.isLocked,
            platform: 'win32',
            displayCount: disp.count,
            displays: disp.displays,
            prohibitedDetected: proc.prohibitedDetected,
            prohibitedProcesses: proc.prohibitedProcesses,
            screenProtectionActive: true,
            kioskActive: this.isLocked,
        };
    }
}
exports.WindowsLockdownProvider = WindowsLockdownProvider;
