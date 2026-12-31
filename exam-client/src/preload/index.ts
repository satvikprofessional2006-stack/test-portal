import { contextBridge, ipcRenderer } from 'electron';

export interface ExamClientBridge {
  isDesktopClient: boolean;
  getPlatformInfo: () => Promise<{
    platform: string;
    providerName: string;
    backendUrl: string;
    isDev: boolean;
  }>;
  getDisplays: () => Promise<{
    passed: boolean;
    count: number;
    displays: any[];
  }>;
  checkProcesses: () => Promise<{
    prohibitedDetected: boolean;
    prohibitedProcesses: string[];
    totalChecked: number;
    scanTimestamp: string;
  }>;
  enterLockdown: () => Promise<boolean>;
  exitLockdown: () => Promise<boolean>;
  getLockdownStatus: () => Promise<any>;
  getNativeAssessmentStatus: () => Promise<any>;
  createLockdownAttestation: (challenge: any) => Promise<any>;
  adminOverrideExit: () => Promise<boolean>;
  getPendingLaunch: () => Promise<{ examId: string; ticket: string; server?: string; rawUrl?: string } | null>;
  onDisplayChanged: (callback: (data: any) => void) => () => void;
  onProhibitedProcessDetected: (callback: (data: any) => void) => () => void;
  onLockdownLoss: (callback: (data: any) => void) => () => void;
  onLockdownRestored: (callback: (data: any) => void) => () => void;
  onNativeAssessmentEvent: (callback: (data: any) => void) => () => void;
  onDuplicateInstanceAttempt?: (callback: (data: any) => void) => () => void;
  onLaunchDeepLink: (callback: (data: { examId: string; ticket: string; server?: string; rawUrl?: string }) => void) => () => void;
}

const examClientBridge: ExamClientBridge = {
  isDesktopClient: true,
  getPlatformInfo: () => ipcRenderer.invoke('exam:get-platform'),
  getDisplays: () => ipcRenderer.invoke('exam:get-displays'),
  checkProcesses: () => ipcRenderer.invoke('exam:check-processes'),
  enterLockdown: () => ipcRenderer.invoke('exam:enter-lockdown'),
  exitLockdown: () => ipcRenderer.invoke('exam:exit-lockdown'),
  getLockdownStatus: () => ipcRenderer.invoke('exam:get-lockdown-status'),
  getNativeAssessmentStatus: () => ipcRenderer.invoke('exam:get-native-assessment-status'),
  createLockdownAttestation: (challenge: any) => ipcRenderer.invoke('exam:create-lockdown-attestation', challenge),
  adminOverrideExit: () => ipcRenderer.invoke('exam:admin-override-exit'),
  getPendingLaunch: () => ipcRenderer.invoke('exam:get-pending-launch'),

  onDisplayChanged: (callback: (data: any) => void) => {
    const subscription = (_event: any, data: any) => callback(data);
    ipcRenderer.on('exam:display-changed', subscription);
    return () => {
      ipcRenderer.removeListener('exam:display-changed', subscription);
    };
  },

  onProhibitedProcessDetected: (callback: (data: any) => void) => {
    const subscription = (_event: any, data: any) => callback(data);
    ipcRenderer.on('exam:prohibited-process', subscription);
    return () => {
      ipcRenderer.removeListener('exam:prohibited-process', subscription);
    };
  },

  onLockdownLoss: (callback: (data: any) => void) => {
    const subscription = (_event: any, data: any) => callback(data);
    ipcRenderer.on('exam:lockdown-loss', subscription);
    return () => {
      ipcRenderer.removeListener('exam:lockdown-loss', subscription);
    };
  },

  onLockdownRestored: (callback: (data: any) => void) => {
    const subscription = (_event: any, data: any) => callback(data);
    ipcRenderer.on('exam:lockdown-restored', subscription);
    return () => {
      ipcRenderer.removeListener('exam:lockdown-restored', subscription);
    };
  },

  onNativeAssessmentEvent: (callback: (data: any) => void) => {
    const subscription = (_event: any, data: any) => callback(data);
    ipcRenderer.on('exam:native-assessment-event', subscription);
    return () => {
      ipcRenderer.removeListener('exam:native-assessment-event', subscription);
    };
  },
  onDuplicateInstanceAttempt: (callback: (data: any) => void) => {
    const subscription = (_event: any, data: any) => callback(data);
    ipcRenderer.on('exam:duplicate-instance-attempt', subscription);
    return () => {
      ipcRenderer.removeListener('exam:duplicate-instance-attempt', subscription);
    };
  },
  onLaunchDeepLink: (callback: (data: any) => void) => {
    const subscription = (_event: any, data: any) => callback(data);
    ipcRenderer.on('exam:launch-deep-link', subscription);
    return () => {
      ipcRenderer.removeListener('exam:launch-deep-link', subscription);
    };
  },
};

contextBridge.exposeInMainWorld('examClient', examClientBridge);
