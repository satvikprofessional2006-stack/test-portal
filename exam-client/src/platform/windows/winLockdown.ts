import { ILockdownProvider, LockdownStatus, ProcessCheckResult, DisplayInfo } from '../types';
import { screen, globalShortcut } from 'electron';
import { exec } from 'child_process';
import { promisify } from 'util';

const execAsync = promisify(exec);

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

export class WindowsLockdownProvider implements ILockdownProvider {
  readonly platformName = 'Windows';
  private isLocked: boolean = false;
  private registeredShortcuts: string[] = [];

  async enterLockdown(window: any): Promise<boolean> {
    try {
      if (!window || window.isDestroyed()) return false;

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
    } catch (err) {
      console.error('[WindowsLockdown] Failed to enter lockdown:', err);
      return false;
    }
  }

  async exitLockdown(window: any): Promise<boolean> {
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
    } catch (err) {
      console.error('[WindowsLockdown] Failed to exit lockdown:', err);
      return false;
    }
  }

  async enforceSingleDisplay(): Promise<{ passed: boolean; count: number; displays: DisplayInfo[] }> {
    const allDisplays = screen.getAllDisplays();
    const displays: DisplayInfo[] = allDisplays.map((d, index) => ({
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

  async checkProhibitedProcesses(): Promise<ProcessCheckResult> {
    try {
      // Query Windows processes via tasklist
      const { stdout } = await execAsync('tasklist /FO CSV /NH');
      const lines = stdout.toLowerCase().split('\n');
      const detected: string[] = [];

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
    } catch (err) {
      console.warn('[WindowsLockdown] Process check warning:', err);
      return {
        prohibitedDetected: false,
        prohibitedProcesses: [],
        totalChecked: 0,
        scanTimestamp: new Date().toISOString(),
      };
    }
  }

  async enableScreenProtection(window: any): Promise<boolean> {
    if (window && !window.isDestroyed()) {
      window.setContentProtection(true);
      return true;
    }
    return false;
  }

  async disableSystemShortcuts(): Promise<void> {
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
        const success = globalShortcut.register(shortcut, () => {
          // Swallowed shortcut
        });
        if (success) {
          this.registeredShortcuts.push(shortcut);
        }
      } catch {}
    }
  }

  async restoreSystemShortcuts(): Promise<void> {
    for (const shortcut of this.registeredShortcuts) {
      try {
        globalShortcut.unregister(shortcut);
      } catch {}
    }
    this.registeredShortcuts = [];
  }

  async getStatus(): Promise<LockdownStatus> {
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
