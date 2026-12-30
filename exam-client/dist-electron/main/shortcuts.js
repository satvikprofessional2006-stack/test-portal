"use strict";
/**
 * Institutional Exam Client — Developer Shortcut & Startup Argument Hardening
 *
 * Provides defense-in-depth inspection shortcut suppression and CLI audit
 * for the Electron main process.
 * NOTE: These controls are defense-in-depth and do NOT replace macOS native AAC.
 */
Object.defineProperty(exports, "__esModule", { value: true });
exports.PROHIBITED_CLI_DEBUG_SWITCHES = void 0;
exports.isDeveloperShortcut = isDeveloperShortcut;
exports.auditStartupArguments = auditStartupArguments;
/**
 * Prohibited developer debugging command-line switches in production.
 */
exports.PROHIBITED_CLI_DEBUG_SWITCHES = [
    '--remote-debugging-port',
    '--remote-debugging-pipe',
    '--remote-debugging-address',
    '--remote-allow-origins',
    '--inspect',
    '--inspect-brk',
    '--inspect-port',
    '--host-rules',
];
/**
 * Determines whether a keyboard input event matches Chromium/Electron developer tooling.
 * Strictly preserves normal student examination inputs (copy, paste, cut, undo, select all, arrows, Monaco navigation).
 */
function isDeveloperShortcut(input) {
    if (input.type === 'keyUp') {
        return false;
    }
    const key = input.key ? input.key.toLowerCase() : '';
    const isCtrlOrMeta = Boolean(input.control || input.meta);
    const isShift = Boolean(input.shift);
    const isAlt = Boolean(input.alt);
    // 1. Cross-platform F12 DevTools toggle
    if (input.key === 'F12') {
        return true;
    }
    // 2. DevTools Launch / Toggle:
    // - macOS: Cmd + Option + I
    // - Cross-platform: Cmd/Ctrl + Shift + I
    if (key === 'i') {
        if (input.meta && isAlt)
            return true;
        if (isCtrlOrMeta && isShift)
            return true;
    }
    // 3. Inspect Element:
    // - macOS: Cmd + Option + C
    // - Cross-platform: Cmd/Ctrl + Shift + C
    if (key === 'c') {
        if (input.meta && isAlt)
            return true;
        if (isCtrlOrMeta && isShift)
            return true;
    }
    // 4. Developer Console:
    // - macOS: Cmd + Option + J
    // - Windows/Linux: Ctrl + Shift + J
    if (key === 'j') {
        if (input.meta && isAlt)
            return true;
        if (isCtrlOrMeta && isShift)
            return true;
    }
    // 5. View Page Source:
    // - macOS: Cmd + Option + U
    // - Windows/Linux: Ctrl + U
    if (key === 'u') {
        if (input.meta && isAlt)
            return true;
        if (input.control && !isAlt && !isShift && !input.meta)
            return true;
    }
    // 6. Navigation / Reload Disruption:
    // - F5
    // - Cmd/Ctrl + R
    // - Cmd/Ctrl + Shift + R
    if (input.key === 'F5') {
        return true;
    }
    if (key === 'r' && isCtrlOrMeta) {
        return true;
    }
    return false;
}
/**
 * Audits process startup arguments to ensure no remote debugging or node inspection
 * ports are active in a production/packaged runtime.
 */
function auditStartupArguments(argv, isProduction) {
    if (!isProduction) {
        return { safe: true };
    }
    for (const arg of argv) {
        const lower = arg.toLowerCase();
        for (const prohibited of exports.PROHIBITED_CLI_DEBUG_SWITCHES) {
            if (lower.startsWith(prohibited)) {
                return {
                    safe: false,
                    prohibitedFound: arg,
                };
            }
        }
    }
    return { safe: true };
}
