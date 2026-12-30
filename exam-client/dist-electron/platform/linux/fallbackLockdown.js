"use strict";
Object.defineProperty(exports, "__esModule", { value: true });
exports.FallbackLockdownProvider = void 0;
const electron_1 = require("electron");
const child_process_1 = require("child_process");
const util_1 = require("util");
const execAsync = (0, util_1.promisify)(child_process_1.exec);
class FallbackLockdownProvider {
    platformName = 'Linux / Fallback';
    isLocked = false;
    registeredShortcuts = [];
    async enterLockdown(window) {
        try {
            if (!window || window.isDestroyed())
                return false;
            window.setKiosk(true);
            window.setAlwaysOnTop(true);
            window.setFullScreen(true);
            window.setContentProtection(true);
            await this.disableSystemShortcuts();
            this.isLocked = true;
            return true;
        }
        catch (err) {
            console.error('[FallbackLockdown] Failed to enter lockdown:', err);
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
            console.error('[FallbackLockdown] Failed to exit lockdown:', err);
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
            const { stdout } = await execAsync('ps -ax -o comm=');
            const lines = stdout.toLowerCase().split('\n');
            const detected = [];
            const prohibited = ['discord', 'slack', 'teams', 'zoom', 'obs', 'teamviewer', 'anydesk', 'chrome', 'firefox'];
            for (const line of lines) {
                for (const app of prohibited) {
                    if (line.includes(`/${app}`) || line.endsWith(app)) {
                        if (!detected.includes(app))
                            detected.push(app);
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
        catch {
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
        const shortcuts = ['Alt+Tab', 'Alt+F4', 'Ctrl+Alt+T'];
        for (const s of shortcuts) {
            try {
                const ok = electron_1.globalShortcut.register(s, () => { });
                if (ok)
                    this.registeredShortcuts.push(s);
            }
            catch { }
        }
    }
    async restoreSystemShortcuts() {
        for (const s of this.registeredShortcuts) {
            try {
                electron_1.globalShortcut.unregister(s);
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
            platform: 'linux',
            displayCount: disp.count,
            displays: disp.displays,
            prohibitedDetected: proc.prohibitedDetected,
            prohibitedProcesses: proc.prohibitedProcesses,
            screenProtectionActive: true,
            kioskActive: this.isLocked,
        };
    }
}
exports.FallbackLockdownProvider = FallbackLockdownProvider;
