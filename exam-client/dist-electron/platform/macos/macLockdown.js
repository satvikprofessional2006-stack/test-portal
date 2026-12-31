"use strict";
Object.defineProperty(exports, "__esModule", { value: true });
exports.MacLockdownProvider = void 0;
const electron_1 = require("electron");
const child_process_1 = require("child_process");
const util_1 = require("util");
const nativeAssessment_1 = require("./nativeAssessment");
const execAsync = (0, util_1.promisify)(child_process_1.exec);
// Known prohibited applications on macOS during exam
const PROHIBITED_APPS_MAC = [
    'discord',
    'slack',
    'teams',
    'microsoft teams',
    'zoom.us',
    'zoom',
    'obs',
    'obs-studio',
    'webex',
    'cisco webex',
    'teamviewer',
    'anydesk',
    'quicktime player',
    'screen sharing',
    'google chrome',
    'safari',
    'firefox',
    'brave browser',
    'microsoft edge',
    'telegram',
    'whatsapp',
    'skype',
    'chatgpt',
    'copilot',
    'code',
    'visual studio code',
    'sublime_text',
    'atom',
    'iterm',
    'iterm2',
];
class MacLockdownProvider {
    platformName = 'macOS';
    isLocked = false;
    registeredShortcuts = [];
    async enterLockdown(window) {
        try {
            if (!window || window.isDestroyed())
                return false;
            // 1. Enforce secondary desktop defenses (kiosk + topmost level)
            window.setKiosk(true);
            window.setAlwaysOnTop(true, 'screen-saver');
            window.setFullScreen(true);
            // 2. Hardware-level Screen Capture / Recording Prevention
            window.setContentProtection(true);
            // 3. Disable OS Shortcuts (secondary layer)
            await this.disableSystemShortcuts();
            // 4. Primary OS Lockdown: Start native Apple Automatic Assessment Configuration
            let nativeSuccess = false;
            try {
                const nativeRes = await nativeAssessment_1.nativeAssessment.startAssessment();
                nativeSuccess = nativeRes.success && nativeRes.state === 'ACTIVE';
            }
            catch (startErr) {
                console.error(`[MacLockdown] Native OS assessment failed to start: ${startErr?.message || startErr}`);
                nativeSuccess = false;
            }
            const nativeStatus = nativeAssessment_1.nativeAssessment.getStatus();
            // Security Hardening: In production, testModeActive is strictly forbidden.
            const canUseTestMode = !nativeAssessment_1.nativeAssessment.isProduction() && nativeStatus.testModeActive;
            if (!nativeSuccess && !canUseTestMode) {
                console.error(`[MacLockdown] Native OS assessment failed to confirm ACTIVE state. Reverting lockdown.`);
                // Revert kiosk and secondary defenses so candidate is not trapped in a broken state
                window.setContentProtection(false);
                window.setAlwaysOnTop(false);
                window.setKiosk(false);
                window.setFullScreen(false);
                await this.restoreSystemShortcuts();
                this.isLocked = false;
                return false;
            }
            this.isLocked = true;
            return true;
        }
        catch (err) {
            console.error('[MacLockdown] Failed to enter lockdown:', err);
            if (window && !window.isDestroyed()) {
                window.setContentProtection(false);
                window.setAlwaysOnTop(false);
                window.setKiosk(false);
                window.setFullScreen(false);
            }
            await this.restoreSystemShortcuts();
            this.isLocked = false;
            return false;
        }
    }
    async exitLockdown(window) {
        try {
            // 1. Stop native Apple Automatic Assessment Configuration
            await nativeAssessment_1.nativeAssessment.stopAssessment();
            // 2. Release secondary window controls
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
            console.error('[MacLockdown] Failed to exit lockdown:', err);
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
            // Query macOS processes via ps
            const { stdout } = await execAsync('ps -ax -o comm=');
            const lines = stdout.toLowerCase().split('\n');
            const detected = [];
            for (const line of lines) {
                for (const app of PROHIBITED_APPS_MAC) {
                    if (line.includes(`/${app}`) || line.endsWith(app)) {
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
            console.warn('[MacLockdown] Process check warning:', err);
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
        // Intercept macOS shortcuts so candidate cannot switch windows or force quit
        const shortcutsToBlock = [
            'Command+Q',
            'Command+W',
            'Command+M',
            'Command+H',
            'Command+Tab',
            'Command+Shift+3',
            'Command+Shift+4',
            'Command+Shift+5',
            'Command+Option+Esc',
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
        const nativeStatus = nativeAssessment_1.nativeAssessment.getStatus();
        // In production, isLockedDown is ONLY true if native assessment has confirmed ACTIVE.
        // If running in development test mode, testModeActive is accepted only in non-production environments.
        const canUseTestMode = !nativeAssessment_1.nativeAssessment.isProduction() && nativeStatus.testModeActive;
        const isActuallyLocked = this.isLocked && (nativeStatus.isActive || canUseTestMode);
        return {
            isLockedDown: isActuallyLocked,
            platform: 'darwin',
            displayCount: disp.count,
            displays: disp.displays,
            prohibitedDetected: proc.prohibitedDetected,
            prohibitedProcesses: proc.prohibitedProcesses,
            screenProtectionActive: true,
            kioskActive: this.isLocked,
            nativeAssessment: nativeStatus,
        };
    }
}
exports.MacLockdownProvider = MacLockdownProvider;
