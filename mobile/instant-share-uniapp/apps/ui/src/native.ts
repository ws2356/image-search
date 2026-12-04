/**
 * Purpose: Correlate native requests and release pending work when the page closes.
 * Author: GPT-6 (Codex)
 * Created: 2026-12-05
 */
import { BRIDGE_VERSION, type BridgeRequest, type BridgeResponse } from "@snapget/core";

declare global {
  interface Window {
    uni?: { postMessage(options: { data: BridgeRequest }): void };
    SnapGetReceive?: (message: BridgeResponse) => void;
  }
}

interface PendingRequest {
  resolve: (value: unknown) => void;
  reject: (reason: Error) => void;
  timer: ReturnType<typeof setTimeout>;
}

let pageSequence = 0;

/** Own the request lifecycle for one WebView page. */
export class NativeBridge {
  private readonly pending = new Map<string, PendingRequest>();
  private readonly pageId = `${Date.now().toString(36)}-${++pageSequence}`;
  private requestSequence = 0;
  private disposed = false;
  private readonly receive: (message: BridgeResponse) => void;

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
      else request.reject(new Error(`${message.error.code}: ${message.error.message}`));
    };
    window.SnapGetReceive = this.receive;
  }

  /** Send a bounded request to the App shell; browser preview never simulates native success. */
  request<Result>(
    method: string,
    params: Record<string, unknown> = {},
    timeoutMs = 30_000,
  ): Promise<Result> {
    if (this.disposed) return Promise.reject(new Error("页面已关闭"));
    if (!window.uni) return Promise.reject(new Error("请在 SnapGet App 内使用此功能；浏览器仅用于界面开发。"));
    const id = `${this.pageId}-${++this.requestSequence}`;
    return new Promise<Result>((resolve, reject) => {
      const timer = setTimeout(() => {
        this.pending.delete(id);
        reject(new Error("原生请求超时"));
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
      request.reject(new Error("页面已关闭"));
    }
    this.pending.clear();
    if (window.SnapGetReceive === this.receive) delete window.SnapGetReceive;
  }
}
