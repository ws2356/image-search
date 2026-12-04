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

/** Own the request lifecycle for one WebView page. */
export class NativeBridge {
  private readonly pending = new Map<string, PendingRequest>();

  constructor() {
    window.SnapGetReceive = (message) => {
      if (message.version !== BRIDGE_VERSION) return;
      const request = this.pending.get(message.id);
      if (!request) return;
      clearTimeout(request.timer);
      this.pending.delete(message.id);
      if (message.ok) request.resolve(message.result);
      else request.reject(new Error(`${message.error.code}: ${message.error.message}`));
    };
  }

  /** Send a bounded request to the App shell; browser preview never simulates native success. */
  request<Result>(method: string, params: Record<string, unknown> = {}): Promise<Result> {
    if (!window.uni) return Promise.reject(new Error("请在 SnapGet App 内使用此功能；浏览器仅用于界面开发。"));
    const id = crypto.randomUUID();
    return new Promise<Result>((resolve, reject) => {
      const timer = setTimeout(() => {
        this.pending.delete(id);
        reject(new Error("原生请求超时"));
      }, 30_000);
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
    for (const request of this.pending.values()) {
      clearTimeout(request.timer);
      request.reject(new Error("页面已关闭"));
    }
    this.pending.clear();
    delete window.SnapGetReceive;
  }
}
