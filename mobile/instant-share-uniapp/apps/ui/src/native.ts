/**
 * Purpose: Correlate native requests and release pending work when the page closes.
 * Author: GPT-6 (Codex)
 * Created: 2026-12-05
 */
import { BRIDGE_VERSION, isFeatureQueryError, type BridgeRequest, type BridgeResponse, type NativeEvent } from "@snapget/core";

declare global {
  interface Window {
    uni?: { postMessage(options: { data: BridgeRequest }): void };
    SnapGetReceive?: (message: BridgeResponse) => void;
    SnapGetEvent?: (event: NativeEvent) => void;
  }
}

interface PendingRequest {
  resolve: (value: unknown) => void;
  reject: (reason: Error) => void;
  timer: ReturnType<typeof setTimeout>;
}

let pageSequence = 0;

/** Preserve the native error code and its user-facing message. */
export class NativeRequestError extends Error {
  constructor(readonly code: string, readonly userMessage: string) {
    super(isFeatureQueryError(code) ? userMessage : `${code}: ${userMessage}`);
  }
}

/** Own the request lifecycle for one WebView page. */
export class NativeBridge {
  private readonly pending = new Map<string, PendingRequest>();
  private readonly pageId = `${Date.now().toString(36)}-${++pageSequence}`;
  private requestSequence = 0;
  private disposed = false;
  private readonly receive: (message: BridgeResponse) => void;
  private readonly listeners = new Set<(event: NativeEvent) => void>();
  private readonly receiveEvent = (event: NativeEvent) => {
    if (!this.disposed) for (const listener of this.listeners) listener(event);
  };

  constructor() {
    this.receive = (message) => {
      if (!message || message.version !== BRIDGE_VERSION || typeof message.ok !== "boolean") return;
      const request = this.pending.get(message.id);
      if (!request) return;
      if (!message.ok && (!message.error || typeof message.error.code !== "string" ||
        typeof message.error.message !== "string")) return;
      clearTimeout(request.timer);
      this.pending.delete(message.id);
      if (message.ok) request.resolve(message.result);
      else request.reject(new NativeRequestError(message.error.code, message.error.message));
    };
    window.SnapGetReceive = this.receive;
    window.SnapGetEvent = this.receiveEvent;
  }

  /** Release event handlers with the page that owns them. */
  subscribe(listener: (event: NativeEvent) => void): () => void {
    this.listeners.add(listener);
    return () => { this.listeners.delete(listener); };
  }

  /** Send a bounded request to the App shell; browser preview never simulates native success. */
  request<Result>(
    method: string,
    params: Record<string, unknown> = {},
    timeoutMs = 30_000,
  ): Promise<Result> {
    if (this.disposed) return Promise.reject(new Error("This page has closed."));
    if (!window.uni) return Promise.reject(new Error("Open SnapGet to use this feature."));
    const id = `${this.pageId}-${++this.requestSequence}`;
    return new Promise<Result>((resolve, reject) => {
      const timer = setTimeout(() => {
        this.pending.delete(id);
        reject(new Error("The app did not respond in time."));
      }, timeoutMs);
      this.pending.set(id, { resolve: (value) => resolve(value as Result), reject, timer });
      try {
        window.uni!.postMessage({ data: { version: BRIDGE_VERSION, id, method, params } });
      } catch (error) {
        clearTimeout(timer);
        this.pending.delete(id);
        reject(error);
      }
    });
  }

  /** Reject unresolved requests when their owning page is destroyed. */
  dispose(): void {
    this.disposed = true;
    for (const request of this.pending.values()) {
      clearTimeout(request.timer);
      request.reject(new Error("This page has closed."));
    }
    this.pending.clear();
    this.listeners.clear();
    if (window.SnapGetReceive === this.receive) delete window.SnapGetReceive;
    if (window.SnapGetEvent === this.receiveEvent) delete window.SnapGetEvent;
  }
}
