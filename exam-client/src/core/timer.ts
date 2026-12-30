import { examApi } from './api';

export type TimerCallback = (secondsRemaining: number) => void;
export type ExpiredCallback = () => void;

export class ServerAuthoritativeTimer {
  private secondsRemaining: number = 0;
  private intervalHandle: NodeJS.Timeout | null = null;
  private syncHandle: NodeJS.Timeout | null = null;
  private tickListeners: TimerCallback[] = [];
  private expiredListeners: ExpiredCallback[] = [];
  private isRunning: boolean = false;

  constructor(initialSeconds: number) {
    this.secondsRemaining = Math.max(0, initialSeconds);
  }

  public start() {
    if (this.isRunning) return;
    this.isRunning = true;

    // 1-second local countdown
    this.intervalHandle = setInterval(() => {
      if (this.secondsRemaining <= 1) {
        this.secondsRemaining = 0;
        this.notifyTick();
        this.stop();
        this.notifyExpired();
        return;
      }
      this.secondsRemaining -= 1;
      this.notifyTick();
    }, 1000);

    // 30-second server sync
    this.syncHandle = setInterval(async () => {
      try {
        const timerData = await examApi.getTimer();
        this.secondsRemaining = Math.max(0, timerData.seconds_remaining);
        this.notifyTick();

        if (timerData.status === 'timed_out' || timerData.status === 'auto_submitted' || this.secondsRemaining <= 0) {
          this.stop();
          this.notifyExpired();
        }
      } catch (err) {
        console.warn('[Timer] Failed to sync with server:', err);
      }
    }, 30000);
  }

  public stop() {
    this.isRunning = false;
    if (this.intervalHandle) {
      clearInterval(this.intervalHandle);
      this.intervalHandle = null;
    }
    if (this.syncHandle) {
      clearInterval(this.syncHandle);
      this.syncHandle = null;
    }
  }

  public getSeconds(): number {
    return this.secondsRemaining;
  }

  public onTick(cb: TimerCallback): () => void {
    this.tickListeners.push(cb);
    return () => {
      this.tickListeners = this.tickListeners.filter(l => l !== cb);
    };
  }

  public onExpired(cb: ExpiredCallback): () => void {
    this.expiredListeners.push(cb);
    return () => {
      this.expiredListeners = this.expiredListeners.filter(l => l !== cb);
    };
  }

  private notifyTick() {
    for (const listener of this.tickListeners) {
      listener(this.secondsRemaining);
    }
  }

  private notifyExpired() {
    for (const listener of this.expiredListeners) {
      listener();
    }
  }
}
