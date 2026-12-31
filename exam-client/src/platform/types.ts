export interface DisplayInfo {
  id: number;
  label: string;
  bounds: { x: number; y: number; width: number; height: number };
  isPrimary: boolean;
  internal: boolean;
}

export interface ProcessCheckResult {
  prohibitedDetected: boolean;
  prohibitedProcesses: string[];
  totalChecked: number;
  scanTimestamp: string;
}

export interface LockdownStatus {
  isLockedDown: boolean;
  platform: "darwin" | "win32" | "linux" | string;
  displayCount: number;
  displays: DisplayInfo[];
  prohibitedDetected: boolean;
  prohibitedProcesses: string[];
  screenProtectionActive: boolean;
  kioskActive: boolean;
  nativeAssessment?: {
    isAvailable: boolean;
    state: string;
    isActive: boolean;
    hasSession: boolean;
    testModeActive: boolean;
    lastError: string | null;
    lastErrorCode: number;
    lastErrorDomain?: string;
  };
  hardwareSpecs?: {
    arch: string;
    cpus: number;
    totalMemMb: number;
  };
}

export interface ILockdownProvider {
  readonly platformName: string;
  enterLockdown(window: any): Promise<boolean>;
  exitLockdown(window: any): Promise<boolean>;
  enforceSingleDisplay(): Promise<{ passed: boolean; count: number; displays: DisplayInfo[] }>;
  checkProhibitedProcesses(): Promise<ProcessCheckResult>;
  enableScreenProtection(window: any): Promise<boolean>;
  disableSystemShortcuts(): Promise<void>;
  restoreSystemShortcuts(): Promise<void>;
  getStatus(): Promise<LockdownStatus>;
}
