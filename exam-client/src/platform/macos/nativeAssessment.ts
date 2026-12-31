import path from 'path';
import fs from 'fs';
import { EventEmitter } from 'events';

export type NativeAssessmentState =
  | 'NATIVE_UNAVAILABLE'
  | 'IDLE'
  | 'STARTING'
  | 'ACTIVE'
  | 'FAILED'
  | 'INTERRUPTED'
  | 'ENDING'
  | 'ENDED';

export interface NativeAssessmentEvent {
  event: 'didBegin' | 'failedToBegin' | 'interrupted' | 'didEnd';
  state: NativeAssessmentState;
  timestamp: string;
  error?: string;
  code?: number;
  domain?: string;
}

export interface NativeAssessmentStatus {
  isAvailable: boolean;
  state: NativeAssessmentState;
  isActive: boolean;
  hasSession: boolean;
  testModeActive: boolean;
  lastError: string | null;
  lastErrorCode: number;
  lastErrorDomain?: string;
}

export interface NativeAttestationResult {
  success: boolean;
  signature?: string;
  publicKey?: string;
  deviceId?: string;
  keyId?: string;
  canonicalMessage?: string;
  timestamp?: number;
  nativeState?: string;
  isActive?: boolean;
  clientId?: string;
  isSecureEnclave?: boolean;
  isHardwareBacked?: boolean;
  error?: string;
}

export interface NativePublicKeyResult {
  success: boolean;
  publicKey?: string;
  deviceId?: string;
  keyId?: string;
  algorithm?: string;
  isSecureEnclave?: boolean;
  isHardwareBacked?: boolean;
  diagnostic?: string;
  error?: string;
}

interface RawNativeAddon {
  initBridge: (callback: (evt: any) => void) => { success: boolean; state: string };
  cleanupBridge?: () => boolean;
  startAssessment: (options?: any) => { success: boolean; state: string; error?: string };
  stopAssessment: () => { success: boolean; state: string; message?: string; error?: string };
  isAssessmentActive: () => boolean;
  getAssessmentState: () => {
    state: string;
    isActive: boolean;
    hasSession: boolean;
    lastError: string | null;
    lastErrorCode: number;
    lastErrorDomain?: string;
  };
  getAttestationPublicKey: () => NativePublicKeyResult;
  generateNativeAttestation: (challenge: {
    nonce: string;
    user_id?: number;
    exam_id?: number;
    timestamp?: number;
  }) => NativeAttestationResult;
  simulateEventForTesting?: (eventName: string, payload?: any) => boolean;
  rotateAttestationKeyForTesting?: () => boolean;
  resetAttestationKeyForTesting?: () => boolean;
}

let isElectronPackaged = false;
try {
  // eslint-disable-next-line @typescript-eslint/no-var-requires
  const electron = require('electron');
  isElectronPackaged = electron?.app?.isPackaged ?? false;
} catch {
  isElectronPackaged = false;
}

export class NativeAssessmentManager extends EventEmitter {
  private addon: RawNativeAddon | null = null;
  private currentState: NativeAssessmentState = 'NATIVE_UNAVAILABLE';
  private lastError: string | null = null;
  private lastErrorCode: number = 0;
  private lastErrorDomain?: string;
  private isTestMode: boolean = false;
  private isInitialized: boolean = false;
  private customAddonPath?: string;
  private pendingStartPromise: Promise<{ success: boolean; state: NativeAssessmentState; error?: string }> | null = null;

  public isProduction(): boolean {
    return isElectronPackaged || process.env.NODE_ENV === 'production';
  }

  constructor(customAddonPath?: string) {
    super();
    this.customAddonPath = customAddonPath;

    // Security Hardening: Production builds MUST NOT be able to activate AAC_TEST_MODE
    if (this.isProduction()) {
      this.isTestMode = false;
      if (process.env.AAC_TEST_MODE === 'true') {
        console.warn(
          '[Security] Insecure AAC_TEST_MODE flag detected but STRICTLY REJECTED in production/packaged environment. Native OS assessment confirmation required.'
        );
      }
    } else {
      this.isTestMode = process.env.AAC_TEST_MODE === 'true';
      if (this.isTestMode) {
        console.warn(
          '⚠️ [AAC_TEST_MODE] Development assessment test mode is active (AAC_TEST_MODE=true). This mode is for local plumbing verification only and does NOT provide true OS lockdown.'
        );
      }
    }

    this.loadNativeAddon();
  }

  private loadNativeAddon() {
    if (process.platform !== 'darwin') {
      this.currentState = 'NATIVE_UNAVAILABLE';
      this.lastError = 'macOS Automatic Assessment Configuration is only available on Darwin platform.';
      return;
    }

    if (this.customAddonPath) {
      const resolvedCustomPath = path.isAbsolute(this.customAddonPath)
        ? this.customAddonPath
        : path.resolve(process.cwd(), this.customAddonPath);
      if (!fs.existsSync(resolvedCustomPath)) {
        this.currentState = 'NATIVE_UNAVAILABLE';
        this.lastError = `Explicit native addon path not found: ${resolvedCustomPath}`;
        return;
      }
      try {
        this.addon = require(resolvedCustomPath);
        this.currentState = 'IDLE';
        this.initializeBridge();
        return;
      } catch (err: any) {
        this.currentState = 'NATIVE_UNAVAILABLE';
        this.lastError = `Failed to require explicit native addon: ${err?.message || err}`;
        return;
      }
    }

    const candidatePaths = [
      // 1. Direct dist-native directory (development / pre-packaged)
      path.join(__dirname, '../../../dist-native/mac-assessment.node'),
      // 2. Relative to main dist-electron
      path.join(__dirname, '../../dist-native/mac-assessment.node'),
      path.join(__dirname, '../dist-native/mac-assessment.node'),
      // 3. Packaged app.asar.unpacked
      path.join(process.resourcesPath || '', 'app.asar.unpacked/dist-native/mac-assessment.node'),
      path.join(process.resourcesPath || '', 'dist-native/mac-assessment.node'),
    ];

    let loadedPath: string | null = null;
    for (const p of candidatePaths) {
      if (fs.existsSync(p)) {
        try {
          this.addon = require(p) as RawNativeAddon;
          loadedPath = p;
          break;
        } catch (err: any) {
          console.error(`[NativeAssessment] Failed loading native addon from ${p}:`, err.message);
        }
      }
    }

    if (!this.addon) {
      this.currentState = 'NATIVE_UNAVAILABLE';
      this.lastError = 'Native Automatic Assessment Configuration addon (mac-assessment.node) could not be loaded.';
      console.warn(`[NativeAssessment] ${this.lastError}`);
      return;
    }

    console.log(`[NativeAssessment] Successfully loaded native AAC addon from: ${loadedPath}`);
    this.initializeBridge();
  }

  private initializeBridge(): void {
    if (!this.addon) return;
    try {
      const initResult = this.addon.initBridge((nativeEvt: any) => {
        this.handleNativeEvent(nativeEvt);
      });

      this.currentState = (initResult.state as NativeAssessmentState) || 'IDLE';
      this.isInitialized = true;
    } catch (err: any) {
      this.currentState = 'NATIVE_UNAVAILABLE';
      this.lastError = `Failed to initialize native bridge: ${err.message}`;
      console.error('[NativeAssessment]', this.lastError);
    }
  }

  private handleNativeEvent(evt: any) {
    const eventType = evt.event as NativeAssessmentEvent['event'];
    const nativeState = (evt.state as NativeAssessmentState) || this.currentState;

    console.log(`[NativeAssessment] Native AAC Event: [${eventType}] -> State: [${nativeState}]`);

    this.currentState = nativeState;
    if (evt.error) {
      this.lastError = evt.error;
      this.lastErrorCode = evt.code || 0;
      this.lastErrorDomain = evt.domain;
    }

    const payload: NativeAssessmentEvent = {
      event: eventType,
      state: this.currentState,
      timestamp: evt.timestamp || new Date().toISOString(),
      error: evt.error,
      code: evt.code,
      domain: evt.domain,
    };

    // Emit event to Electron main listeners
    this.emit('assessment-event', payload);
    this.emit(eventType, payload);
  }

  public async startAssessment(timeoutMs: number = 5000): Promise<{ success: boolean; state: NativeAssessmentState; error?: string }> {
    console.log('[NativeAssessment] Structured Log: assessment_start_requested');

    if (!this.addon || !this.isInitialized) {
      this.currentState = 'NATIVE_UNAVAILABLE';
      console.warn('[NativeAssessment] Structured Log: native_assessment_unavailable');
      return {
        success: false,
        state: 'NATIVE_UNAVAILABLE',
        error: this.lastError || 'Native assessment addon is not available.',
      };
    }

    if (this.isAssessmentActive()) {
      return { success: true, state: 'ACTIVE' };
    }

    if (this.pendingStartPromise) {
      return this.pendingStartPromise;
    }

    this.pendingStartPromise = new Promise<{ success: boolean; state: NativeAssessmentState; error?: string }>((resolve, reject) => {
      let timer: NodeJS.Timeout | null = null;

      const cleanup = () => {
        if (timer) {
          clearTimeout(timer);
          timer = null;
        }
        this.removeListener('assessment-event', onEvent);
        this.pendingStartPromise = null;
      };

      const onEvent = (evt: NativeAssessmentEvent) => {
        if (evt.event === 'didBegin') {
          cleanup();
          resolve({ success: true, state: 'ACTIVE' });
        } else if (evt.event === 'failedToBegin') {
          cleanup();
          const err = new Error(evt.error || 'Failed to begin assessment');
          reject(err);
        } else if (evt.event === 'interrupted') {
          cleanup();
          const err = new Error(evt.error || 'Assessment session was interrupted before becoming active');
          reject(err);
        }
      };

      this.on('assessment-event', onEvent);

      timer = setTimeout(() => {
        cleanup();
        this.currentState = 'FAILED';
        this.lastError = `Native assessment startup timed out after ${timeoutMs}ms`;
        console.warn(`[NativeAssessment] Structured Log: assessment_startup_timeout: ${this.lastError}`);
        try {
          this.addon?.stopAssessment?.();
        } catch {}
        reject(new Error(this.lastError));
      }, timeoutMs);

      if (!this.isProduction() && this.isTestMode) {
        console.log('[NativeAssessment] [AAC_TEST_MODE] Simulating asynchronous assessmentSessionDidBegin...');
        this.currentState = 'STARTING';
        setTimeout(() => {
          if (this.addon?.simulateEventForTesting) {
            this.addon.simulateEventForTesting('didBegin');
          } else {
            this.handleNativeEvent({
              event: 'didBegin',
              state: 'ACTIVE',
              timestamp: new Date().toISOString(),
            });
          }
        }, 300);
        return;
      }

      try {
        const res = this.addon.startAssessment();
        if (!res.success) {
          cleanup();
          this.currentState = (res.state as NativeAssessmentState) || 'FAILED';
          this.lastError = res.error || 'Failed to start assessment';
          console.warn(`[NativeAssessment] Structured Log: assessment_begin_failed: ${this.lastError}`);
          reject(new Error(this.lastError));
          return;
        }
        this.currentState = 'STARTING';
      } catch (err: any) {
        cleanup();
        this.currentState = 'FAILED';
        this.lastError = err.message || 'Exception starting assessment session';
        console.error('[NativeAssessment] Structured Log: assessment_begin_failed:', this.lastError);
        reject(new Error(this.lastError));
      }
    });

    return this.pendingStartPromise;
  }

  public async stopAssessment(): Promise<{ success: boolean; state: NativeAssessmentState; error?: string }> {
    console.log('[NativeAssessment] Structured Log: assessment_end_requested');
    this.pendingStartPromise = null;

    if (!this.isProduction() && this.isTestMode) {
      console.log('[NativeAssessment] [AAC_TEST_MODE] Simulating assessmentSessionDidEnd...');
      this.currentState = 'ENDING';
      setTimeout(() => {
        if (this.addon?.simulateEventForTesting) {
          this.addon.simulateEventForTesting('didEnd');
        } else {
          this.handleNativeEvent({
            event: 'didEnd',
            state: 'ENDED',
            timestamp: new Date().toISOString(),
          });
        }
      }, 200);
      return { success: true, state: 'ENDING' };
    }

    if (!this.addon || !this.isInitialized) {
      this.currentState = 'ENDED';
      return { success: true, state: 'ENDED' };
    }

    try {
      const res = this.addon.stopAssessment();
      if (!res.success) {
        return { success: false, state: this.currentState, error: res.error };
      }
      this.currentState = 'ENDING';
      return { success: true, state: 'ENDING' };
    } catch (err: any) {
      this.currentState = 'ENDED';
      return { success: false, state: 'ENDED', error: err.message };
    }
  }

  public isAssessmentActive(): boolean {
    if (!this.isProduction() && this.isTestMode) {
      return this.currentState === 'ACTIVE';
    }
    if (!this.addon || !this.isInitialized) {
      return false;
    }
    return this.addon.isAssessmentActive() && this.currentState === 'ACTIVE';
  }

  public getStatus(): NativeAssessmentStatus {
    const rawState = this.addon && this.isInitialized ? this.addon.getAssessmentState() : null;

    return {
      isAvailable: this.addon !== null && this.isInitialized,
      state: this.currentState,
      isActive: this.isAssessmentActive(),
      hasSession: rawState ? rawState.hasSession : false,
      testModeActive: !this.isProduction() && this.isTestMode,
      lastError: this.lastError,
      lastErrorCode: this.lastErrorCode,
      lastErrorDomain: this.lastErrorDomain,
    };
  }

  public getAttestationPublicKey(): NativePublicKeyResult | null {
    if (!this.addon?.getAttestationPublicKey) return null;
    try {
      return this.addon.getAttestationPublicKey();
    } catch (e: any) {
      console.error('[NativeAssessment] Failed to get attestation public key:', e);
      return null;
    }
  }

  public createAttestation(challenge: {
    nonce: string;
    user_id?: number;
    exam_id?: number;
    timestamp?: number;
  }): NativeAttestationResult {
    if (!this.addon || !this.isInitialized) {
      return {
        success: false,
        error: 'Native assessment addon is not initialized or available.',
      };
    }

    if (!this.isAssessmentActive()) {
      return {
        success: false,
        error: 'Native assessment session is not in ACTIVE state. Attestation signature refused.',
        nativeState: this.currentState,
        isActive: false,
      };
    }

    try {
      return this.addon.generateNativeAttestation(challenge);
    } catch (err: any) {
      console.error('[NativeAssessment] generateNativeAttestation exception:', err);
      return {
        success: false,
        error: err.message || 'Exception during native attestation generation',
      };
    }
  }

  public rotateAttestationKeyForTesting(): boolean {
    if (this.isProduction()) {
      throw new Error('[Security] rotateAttestationKeyForTesting is strictly forbidden in production environment.');
    }
    return this.addon?.rotateAttestationKeyForTesting?.() ?? false;
  }

  public resetAttestationKeyForTesting(): boolean {
    if (this.isProduction()) {
      throw new Error('[Security] resetAttestationKeyForTesting is strictly forbidden in production environment.');
    }
    return this.addon?.resetAttestationKeyForTesting?.() ?? false;
  }

  public simulateForTesting(eventName: string, payload?: any): boolean {
    if (this.isProduction()) {
      throw new Error('[Security] simulateForTesting is strictly forbidden in production environment.');
    }
    const nextState = eventName === 'didBegin' ? 'ACTIVE' : eventName === 'failedToBegin' ? 'FAILED' : eventName === 'interrupted' ? 'INTERRUPTED' : 'ENDED';
    this.currentState = nextState;
    if (this.addon?.simulateEventForTesting) {
      return this.addon.simulateEventForTesting(eventName, payload);
    }
    this.handleNativeEvent({
      event: eventName,
      state: nextState,
      ...payload,
    });
    return true;
  }

  public shutdown() {
    this.pendingStartPromise = null;
    if (this.addon?.cleanupBridge) {
      this.addon.cleanupBridge();
    }
    this.removeAllListeners();
    this.addon = null;
    this.isInitialized = false;
    this.currentState = 'ENDED';
  }
}

// Export singleton instance for Electron main process
export const nativeAssessment = new NativeAssessmentManager();
