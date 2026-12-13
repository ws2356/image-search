/**
 * Purpose: Exercise WebView request ownership, deadlines, and stale native responses.
 * Author: GPT-6 (Codex)
 * Created: 2026-12-05
 */
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import type { BridgeRequest } from "../packages/core/src";
import { NativeBridge } from "../apps/ui/src/native";

const sent: BridgeRequest[] = [];

beforeEach(() => {
  vi.useFakeTimers();
  sent.length = 0;
  vi.stubGlobal("window", {
    uni: { postMessage: ({ data }: { data: BridgeRequest }) => sent.push(data) },
  });
});

afterEach(() => {
  vi.useRealTimers();
  vi.unstubAllGlobals();
});

describe("native bridge lifecycle", () => {
  it("correlates out-of-order responses without browser crypto APIs", async () => {
    const bridge = new NativeBridge();
    const first = bridge.request<string>("first");
    const second = bridge.request<string>("second");
    window.SnapGetReceive!({ version: 1, id: sent[1].id, ok: true, result: "two" });
    window.SnapGetReceive!({ version: 1, id: sent[0].id, ok: true, result: "one" });

    await expect(first).resolves.toBe("one");
    await expect(second).resolves.toBe("two");
    bridge.dispose();
  });

  it("allows a scanner deadline longer than an ordinary RPC", async () => {
    const bridge = new NativeBridge();
    const scanned = bridge.request("scanShareLink", {}, 300_000);
    vi.advanceTimersByTime(40_000);
    window.SnapGetReceive!({ version: 1, id: sent[0].id, ok: true, result: { text: "qr" } });
    await expect(scanned).resolves.toEqual({ text: "qr" });
    bridge.dispose();
  });

  it("rejects a timed-out request and ignores its late response", async () => {
    const bridge = new NativeBridge();
    const pending = bridge.request("status");
    const rejection = expect(pending).rejects.toThrow("The app did not respond in time.");
    vi.advanceTimersByTime(30_000);
    await rejection;
    window.SnapGetReceive!({ version: 1, id: sent[0].id, ok: true, result: "late" });
    bridge.dispose();
  });

  it("rejects pending and new requests when disposed", async () => {
    const bridge = new NativeBridge();
    const pending = bridge.request("status");
    const rejection = expect(pending).rejects.toThrow("This page has closed.");
    bridge.dispose();
    await rejection;
    await expect(bridge.request("status")).rejects.toThrow("This page has closed.");
    expect(window.SnapGetReceive).toBeUndefined();
  });

  it("does not remove a replacement page receiver when the old bridge closes", async () => {
    const oldBridge = new NativeBridge();
    const newBridge = new NativeBridge();
    oldBridge.dispose();
    const pending = newBridge.request("status");
    window.SnapGetReceive!({ version: 1, id: sent[0].id, ok: true, result: "ready" });
    await expect(pending).resolves.toBe("ready");
    newBridge.dispose();
  });

  it("unsubscribes a native event listener without affecting other subscribers", () => {
    const bridge = new NativeBridge();
    const first = vi.fn();
    const second = vi.fn();
    const unsubscribe = bridge.subscribe(first);
    bridge.subscribe(second);
    unsubscribe();
    window.SnapGetEvent!({ event: "back" });
    expect(first).not.toHaveBeenCalled();
    expect(second).toHaveBeenCalledOnce();
    bridge.dispose();
  });

  it("reports an unavailable browser instead of returning native success", async () => {
    delete window.uni;
    const bridge = new NativeBridge();
    await expect(bridge.request("status")).rejects.toThrow("Open SnapGet to use this feature.");
    bridge.dispose();
  });

  it("rejects structured native errors", async () => {
    const bridge = new NativeBridge();
    const pending = bridge.request("scanShareLink");
    window.SnapGetReceive!({
      version: 1, id: sent[0].id, ok: false,
      error: { code: "SCAN_FAILED", message: "canceled" },
    });
    await expect(pending).rejects.toThrow("SCAN_FAILED: canceled");
    bridge.dispose();
  });
  it.each(["PC_FEATURE_UNSUPPORTED", "PC_FEATURE_QUERY_FAILED"])("presents the user-facing message for %s", async (code) => {
    const bridge = new NativeBridge();
    const pending = bridge.request("send");
    window.SnapGetReceive!({
      version: 1, id: sent[0].id, ok: false, error: { code, message: "电脑：请检查连接后重试。" },
    });
    await expect(pending).rejects.toEqual(new Error("电脑：请检查连接后重试。"));
    bridge.dispose();
  });
});
