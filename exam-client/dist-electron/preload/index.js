"use strict";
Object.defineProperty(exports, "__esModule", { value: true });
const electron_1 = require("electron");
const examClientBridge = {
    isDesktopClient: true,
    getPlatformInfo: () => electron_1.ipcRenderer.invoke('exam:get-platform'),
    getDisplays: () => electron_1.ipcRenderer.invoke('exam:get-displays'),
    checkProcesses: () => electron_1.ipcRenderer.invoke('exam:check-processes'),
    enterLockdown: () => electron_1.ipcRenderer.invoke('exam:enter-lockdown'),
    exitLockdown: () => electron_1.ipcRenderer.invoke('exam:exit-lockdown'),
    getLockdownStatus: () => electron_1.ipcRenderer.invoke('exam:get-lockdown-status'),
    getNativeAssessmentStatus: () => electron_1.ipcRenderer.invoke('exam:get-native-assessment-status'),
    createLockdownAttestation: (challenge) => electron_1.ipcRenderer.invoke('exam:create-lockdown-attestation', challenge),
    adminOverrideExit: () => electron_1.ipcRenderer.invoke('exam:admin-override-exit'),
    getPendingLaunch: () => electron_1.ipcRenderer.invoke('exam:get-pending-launch'),
    onDisplayChanged: (callback) => {
        const subscription = (_event, data) => callback(data);
        electron_1.ipcRenderer.on('exam:display-changed', subscription);
        return () => {
            electron_1.ipcRenderer.removeListener('exam:display-changed', subscription);
        };
    },
    onProhibitedProcessDetected: (callback) => {
        const subscription = (_event, data) => callback(data);
        electron_1.ipcRenderer.on('exam:prohibited-process', subscription);
        return () => {
            electron_1.ipcRenderer.removeListener('exam:prohibited-process', subscription);
        };
    },
    onLockdownLoss: (callback) => {
        const subscription = (_event, data) => callback(data);
        electron_1.ipcRenderer.on('exam:lockdown-loss', subscription);
        return () => {
            electron_1.ipcRenderer.removeListener('exam:lockdown-loss', subscription);
        };
    },
    onLockdownRestored: (callback) => {
        const subscription = (_event, data) => callback(data);
        electron_1.ipcRenderer.on('exam:lockdown-restored', subscription);
        return () => {
            electron_1.ipcRenderer.removeListener('exam:lockdown-restored', subscription);
        };
    },
    onNativeAssessmentEvent: (callback) => {
        const subscription = (_event, data) => callback(data);
        electron_1.ipcRenderer.on('exam:native-assessment-event', subscription);
        return () => {
            electron_1.ipcRenderer.removeListener('exam:native-assessment-event', subscription);
        };
    },
    onDuplicateInstanceAttempt: (callback) => {
        const subscription = (_event, data) => callback(data);
        electron_1.ipcRenderer.on('exam:duplicate-instance-attempt', subscription);
        return () => {
            electron_1.ipcRenderer.removeListener('exam:duplicate-instance-attempt', subscription);
        };
    },
    onLaunchDeepLink: (callback) => {
        const subscription = (_event, data) => callback(data);
        electron_1.ipcRenderer.on('exam:launch-deep-link', subscription);
        return () => {
            electron_1.ipcRenderer.removeListener('exam:launch-deep-link', subscription);
        };
    },
};
electron_1.contextBridge.exposeInMainWorld('examClient', examClientBridge);
