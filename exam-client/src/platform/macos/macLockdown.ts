import { ILockdownProvider, LockdownStatus, ProcessCheckResult, DisplayInfo } from '../types';
import { screen, globalShortcut } from 'electron';
import { exec } from 'child_process';
import { promisify } from 'util';
import { nativeAssessment } from './nativeAssessment';

const execAsync = promisify(exec);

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

export class MacLockdownProvider implements ILockdownProvider {
  readonly platformName = 'macOS';
  private isLocked: boolean = false;
  private registeredShortcuts: string[] = [];

  async enterLockdown(window: any): Promise<boolean> {
    try {
      if (!window || window.isDestroyed()) return false;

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
        const nativeRes = await nativeAssessment.startAssessment();
        nativeSuccess = nativeRes.success && nativeRes.state === 'ACTIVE';
      } catch (startErr: any) {
        console.error(`[MacLockdown] Native OS assessment failed to start: ${startErr?.message || startErr}`);
        nativeSuccess = false;
      }

      const nativeStatus = nativeAssessment.getStatus();

      // Security Hardening: In production, testModeActive is strictly forbidden.
      const canUseTestMode = !nativeAssessment.isProduction() && nativeStatus.testModeActive;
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
    } catch (err) {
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

  async exitLockdown(window: any): Promise<boolean> {
    try {
      // 1. Stop native Apple Automatic Assessment Configuration
      await nativeAssessment.stopAssessment();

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
    } catch (err) {
      console.error('[MacLockdown] Failed to exit lockdown:', err);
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
      // Query macOS processes via ps
      const { stdout } = await execAsync('ps -ax -o comm=');
      const lines = stdout.toLowerCase().split('\n');
      const detected: string[] = [];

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
    } catch (err) {
      console.warn('[MacLockdown] Process check warning:', err);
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
    const nativeStatus = nativeAssessment.getStatus();

    // In production, isLockedDown is ONLY true if native assessment has confirmed ACTIVE.
    // If running in development test mode, testModeActive is accepted only in non-production environments.
    const canUseTestMode = !nativeAssessment.isProduction() && nativeStatus.testModeActive;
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
