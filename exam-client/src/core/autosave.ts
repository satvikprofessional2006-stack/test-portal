import { examApi } from './api';

export type AutosaveStatus = 'saved' | 'saving' | 'unsaved' | 'error';
export type AutosaveStatusListener = (status: AutosaveStatus) => void;

interface PendingDraft {
  examId: number;
  questionId: number;
  language: string;
  code: string;
  timestamp: number;
}

export class ZeroLossAutosaveManager {
  private examId: number;
  private debounceMs: number;
  private pendingDraft: PendingDraft | null = null;
  private debounceTimer: NodeJS.Timeout | null = null;
  private retryTimer: NodeJS.Timeout | null = null;
  private currentStatus: AutosaveStatus = 'saved';
  private statusListeners: AutosaveStatusListener[] = [];

  constructor(examId: number, debounceMs = 2500) {
    this.examId = examId;
    this.debounceMs = debounceMs;

    if (typeof window !== 'undefined') {
      window.addEventListener('online', () => {
        if (this.currentStatus === 'error' && this.pendingDraft) {
          this.flush();
        }
      });
    }
  }

  public registerStatusListener(cb: AutosaveStatusListener): () => void {
    this.statusListeners.push(cb);
    cb(this.currentStatus);
    return () => {
      this.statusListeners = this.statusListeners.filter(l => l !== cb);
    };
  }

  private setStatus(status: AutosaveStatus) {
    this.currentStatus = status;
    for (const listener of this.statusListeners) {
      listener(status);
    }
  }

  public recordChange(questionId: number, language: string, code: string) {
    const draft: PendingDraft = {
      examId: this.examId,
      questionId,
      language,
      code,
      timestamp: Date.now(),
    };

    this.pendingDraft = draft;
    this.setStatus('unsaved');

    // 1. Instant local persistence (offline fault tolerance)
    try {
      const localKey = `exam_cache_${this.examId}_q${questionId}_${language}`;
      localStorage.setItem(localKey, JSON.stringify(draft));
    } catch {}

    // 2. Debounced server persistence
    if (this.debounceTimer) clearTimeout(this.debounceTimer);
    this.debounceTimer = setTimeout(() => {
      this.flush();
    }, this.debounceMs);
  }

  public async flush(): Promise<boolean> {
    if (!this.pendingDraft) return true;

    if (this.debounceTimer) {
      clearTimeout(this.debounceTimer);
      this.debounceTimer = null;
    }

    const draftToSend = { ...this.pendingDraft };
    this.setStatus('saving');

    try {
      await examApi.autosave({
        question_id: draftToSend.questionId,
        language: draftToSend.language,
        code: draftToSend.code,
        is_primary_language: true,
      });

      this.setStatus('saved');

      if (this.retryTimer) {
        clearInterval(this.retryTimer);
        this.retryTimer = null;
      }
      return true;
    } catch (err) {
      console.warn('[Autosave] Failed to persist draft to backend:', err);
      this.setStatus('error');

      // Schedule retry every 4s
      if (!this.retryTimer) {
        this.retryTimer = setInterval(() => {
          this.flush();
        }, 4000);
      }
      return false;
    }
  }

  public async recoverDraft(
    questionId: number,
    preferredLanguage: string
  ): Promise<{ code: string; language: string; recoveredFromLocal: boolean }> {
    // 1. Fetch from server
    let serverDraft = '';
    let serverLang = preferredLanguage;
    let serverTime = 0;

    try {
      const drafts = await examApi.getDrafts(questionId);
      const primary = drafts.find(d => d.is_primary_language) || drafts[0];
      if (primary) {
        serverDraft = primary.code;
        serverLang = primary.language;
        serverTime = new Date(primary.updated_at || 0).getTime();
      }
    } catch {}

    // 2. Check local storage
    let localCode = '';
    let localLang = serverLang;
    let localTime = 0;

    try {
      const localKey = `exam_cache_${this.examId}_q${questionId}_${preferredLanguage}`;
      const raw = localStorage.getItem(localKey);
      if (raw) {
        const parsed = JSON.parse(raw);
        localCode = parsed.code || '';
        localLang = parsed.language || preferredLanguage;
        localTime = parsed.timestamp || 0;
      }
    } catch {}

    // 3. Reconcile: Pick the newer one
    if (localCode && localTime > serverTime) {
      return { code: localCode, language: localLang, recoveredFromLocal: true };
    }

    return { code: serverDraft, language: serverLang, recoveredFromLocal: false };
  }

  public destroy() {
    if (this.debounceTimer) clearTimeout(this.debounceTimer);
    if (this.retryTimer) clearInterval(this.retryTimer);
    this.statusListeners = [];
  }
}
