import { examApi } from './api';

export class ExamHeartbeatService {
  private intervalHandle: NodeJS.Timeout | null = null;
  private currentQuestionOrder: number = 1;
  private consecutiveFailures: number = 0;
  private failureCallback: ((failures: number) => void) | null = null;
  private recoveryCallback: (() => void) | null = null;

  constructor(
    private intervalMs: number = 25000,
    private lockdownStatusProvider: () => string = () => 'active',
    private deviceInfoProvider: () => any = () => ({})
  ) {}

  public setQuestionOrder(order: number) {
    this.currentQuestionOrder = order;
  }

  public onConnectionDegraded(cb: (failures: number) => void) {
    this.failureCallback = cb;
  }

  public onConnectionRestored(cb: () => void) {
    this.recoveryCallback = cb;
  }

  public start() {
    if (this.intervalHandle) return;

    this.sendPing();
    this.intervalHandle = setInterval(() => {
      this.sendPing();
    }, this.intervalMs);
  }

  public stop() {
    if (this.intervalHandle) {
      clearInterval(this.intervalHandle);
      this.intervalHandle = null;
    }
  }

  private async sendPing() {
    try {
      await examApi.sendHeartbeat({
        current_question_order: this.currentQuestionOrder,
        lockdown_status: this.lockdownStatusProvider(),
        device_info: this.deviceInfoProvider(),
        network_info: {
          online: typeof navigator !== 'undefined' ? navigator.onLine : true,
          timestamp: new Date().toISOString(),
        },
      });

      if (this.consecutiveFailures > 0) {
        this.consecutiveFailures = 0;
        if (this.recoveryCallback) this.recoveryCallback();
      }
    } catch (err) {
      this.consecutiveFailures += 1;
      console.warn(`[Heartbeat] Heartbeat failed (strike ${this.consecutiveFailures}):`, err);
      if (this.failureCallback) {
        this.failureCallback(this.consecutiveFailures);
      }
    }
  }
}
