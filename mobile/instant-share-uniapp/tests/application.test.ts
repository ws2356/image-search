/**
 * Purpose: Verify bridge snapshot ordering, active-flow decisions and untrusted result handling.
 * Author: GPT-6 (Codex)
 * Created: 2026-12-05
 */
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { ApplicationController } from "../apps/ui/src/controller";
import { NativeBridge } from "../apps/ui/src/native";
import {
  htmlPreviewDocument, isTransferActive, receiveSummary, safeExternalLink, outboundFiles, outboundFileIcon,
  isFeatureQueryFailure, OUTBOUND_FEATURE_DEPENDENCIES, PC_FEATURES,
  type ApplicationSnapshot, type BridgeRequest, type TransferFlow,
} from "../packages/core/src";

const sent: BridgeRequest[] = [];
const empty = (revision: number): ApplicationSnapshot => ({
  revision, hasSucceeded: false, inbox: [], peers: [], links: [], devices: [], entryError: "",
});
const flow = (phase: TransferFlow["phase"]): TransferFlow => ({
  id: "flow", mode: "receive", phase, name: "PC", message: "", completed: 0, total: 0, items: [],
});
const shareLink = "https://dl.boldman.net/share?ips=127.0.0.1&p=8080&sp=9443&sid=session&opt=1234";

function reply(result: unknown) {
  window.SnapGetReceive!({ version: 1, id: sent.at(-1)!.id, ok: true, result });
}

beforeEach(() => {
  vi.useFakeTimers();
  sent.length = 0;
  vi.stubGlobal("window", { uni: { postMessage: ({ data }: { data: BridgeRequest }) => sent.push(data) } });
});
afterEach(() => {
  vi.useRealTimers();
  vi.unstubAllGlobals();
});

describe("application snapshot ownership", () => {
  it("auto-selects the pending item and preserves it during discovery updates", () => {
    const controller = new ApplicationController(new NativeBridge());
    const first = { id: "first", type: "text" as const, text: "first", ignored: 0 };
    const second = { id: "second", type: "file" as const, files: [], ignored: 0 };
    window.SnapGetEvent!({ ...empty(1), inbox: [first] });
    expect(controller.state.selectedPayloadId).toBe("first");
    controller.state.error = "Previous transfer failed";
    window.SnapGetEvent!({ ...empty(2), inbox: [first] });
    expect(controller.state.selectedPayloadId).toBe("first");
    window.SnapGetEvent!({ ...empty(3), inbox: [] });
    window.SnapGetEvent!({ ...empty(4), inbox: [second] });
    expect(controller.state.selectedPayloadId).toBe("second");
    expect(controller.state.error).toBe("");
    window.SnapGetEvent!({ ...empty(5), inbox: [second] });
    expect(controller.state.selectedPayloadId).toBe("second");
    window.SnapGetEvent!(empty(6));
    expect(controller.state.selectedPayloadId).toBe("");
    controller.dispose();
  });

  it("blocks adding a second item from every content source", async () => {
    const controller = new ApplicationController(new NativeBridge());
    const snapshot = { ...empty(1), inbox: [{ id: "text", type: "text" as const, text: "keep", ignored: 0 }] };
    window.SnapGetEvent!(snapshot);
    for (const source of ["photos", "files", "clipboard"] as const) await controller.selectContent(source);
    expect(sent).toHaveLength(0);
    expect(controller.state.snapshot.inbox).toEqual(snapshot.inbox);
    controller.dispose();
  });

  it("allows choosing again after deleting the pending item", async () => {
    const controller = new ApplicationController(new NativeBridge());
    window.SnapGetEvent!({ ...empty(1), inbox: [{ id: "text", type: "text", text: "remove", ignored: 0 }] });
    const dismiss = controller.action("dismiss", { id: "text" });
    window.SnapGetReceive!({ version: 1, id: sent[0].id, ok: true, result: empty(2) });
    await dismiss;
    expect(controller.state.selectedPayloadId).toBe("");
    const pending = controller.selectContent("photos");
    expect(sent[1].method).toBe("selectContent");
    expect(controller.state.preparingContent).toBe(true);
    window.SnapGetReceive!({ version: 1, id: sent[1].id, ok: true, result: {
      ...empty(3), inbox: [{ id: "replacement", type: "text", text: "new", ignored: 0 }],
    } });
    await pending;
    expect(controller.state.selectedPayloadId).toBe("replacement");
    expect(controller.state.preparingContent).toBe(false);
    controller.dispose();
  });

  it("blocks concurrent pickers and leaves no content after cancellation", async () => {
    const controller = new ApplicationController(new NativeBridge());
    const pending = controller.selectContent("photos");
    await controller.selectContent("files");
    expect(sent).toHaveLength(1);
    expect(sent[0].params).toEqual({ source: "photos" });
    expect(controller.state.preparingContent).toBe(true);
    window.SnapGetReceive!({ version: 1, id: sent[0].id, ok: true, result: empty(1) });
    await pending;
    expect(controller.state.snapshot.inbox).toEqual([]);
    expect(controller.state.busy).toBe(false);
    expect(controller.state.preparingContent).toBe(false);
    controller.dispose();
  });

  it("clears content preparation when the native loader fails", async () => {
    const controller = new ApplicationController(new NativeBridge());
    const pending = controller.selectContent("photos");
    window.SnapGetReceive!({ version: 1, id: sent[0].id, ok: false, error: {
      code: "NATIVE_ERROR", message: "Could not load the video.",
    } });
    await pending;
    expect(controller.state.preparingContent).toBe(false);
    expect(controller.state.error).toContain("Could not load the video.");
    controller.dispose();
  });

  it("does not overwrite a newer progress event with an older RPC response", async () => {
    const controller = new ApplicationController(new NativeBridge());
    const pending = controller.action("snapshot");
    window.SnapGetEvent!({ ...empty(5), flow: flow("completed") });
    window.SnapGetReceive!({ version: 1, id: sent[0].id, ok: true, result: { ...empty(4), flow: flow("receiving") } });
    await pending;
    expect(controller.state.snapshot.flow?.phase).toBe("completed");
    controller.dispose();
  });

  it("allows cancellation while a long request is still unresolved", async () => {
    const controller = new ApplicationController(new NativeBridge());
    const receive = controller.action("receive");
    const cancel = controller.action("cancel", { flowId: "flow" });
    window.SnapGetReceive!({ version: 1, id: sent[1].id, ok: true, result: { ...empty(3), flow: flow("canceled") } });
    await cancel;
    expect(controller.state.busy).toBe(true);
    window.SnapGetReceive!({ version: 1, id: sent[0].id, ok: true, result: { ...empty(2), flow: flow("receiving") } });
    await receive;
    expect(controller.state.snapshot.flow?.phase).toBe("canceled");
    expect(controller.state.busy).toBe(false);
    controller.dispose();
  });

  it("preserves a queued link when the native bridge rejects receiving it", async () => {
    const controller = new ApplicationController(new NativeBridge());
    const link = "https://dl.boldman.net/share?ips=127.0.0.1&p=8080&sp=9443&sid=session&opt=1234";
    window.SnapGetEvent!({ ...empty(1), links: [link], flow: flow("receiving") });
    const pending = controller.receiveLink(link);
    window.SnapGetReceive!({
      version: 1, id: sent[0].id, ok: false, error: { code: "NATIVE_ERROR", message: "Unable to start" },
    });
    await pending;
    expect(sent.map((request) => request.method)).toEqual(["receive"]);
    expect(controller.state.snapshot.links).toEqual([link]);
    controller.dispose();
  });

  it("starts a cold-open share as soon as the mobile bridge snapshot is ready", async () => {
    const controller = new ApplicationController(new NativeBridge());
    const connecting = controller.connect();
    reply({ available: true });
    await vi.advanceTimersByTimeAsync(0);
    expect(sent.map(({ method }) => method)).toEqual(["status", "snapshot"]);
    reply({ ...empty(1), links: [shareLink] });
    await connecting;
    await vi.advanceTimersByTimeAsync(0);
    expect(sent.at(-1)).toMatchObject({ method: "receive", params: { link: { sessionId: "session" } } });

    window.SnapGetEvent!({ ...empty(2), links: [shareLink], flow: flow("receiving") });
    await vi.advanceTimersByTimeAsync(0);
    expect(sent.filter(({ method }) => method === "receive")).toHaveLength(1);
    reply({ ...empty(3), links: [shareLink], flow: flow("receiving") });
    await vi.advanceTimersByTimeAsync(0);
    expect(sent.at(-1)).toMatchObject({ method: "dismissLink", params: { link: shareLink } });
    reply({ ...empty(4), flow: flow("receiving") });
    await vi.advanceTimersByTimeAsync(0);
    expect(controller.state.snapshot.links).toEqual([]);
    controller.dispose();
  });

  it("starts a new share during an active transfer and restores the previous result after Done", async () => {
    const controller = new ApplicationController(new NativeBridge());
    controller.state.available = true;
    window.SnapGetEvent!({ ...empty(1), links: [shareLink], flow: flow("receiving") });
    await vi.advanceTimersByTimeAsync(0);
    expect(sent.map(({ method }) => method)).toEqual(["receive"]);
    expect(controller.state.snapshot.flow?.phase).toBe("receiving");

    reply({ ...empty(2), flow: { ...flow("completed"), id: "new-flow" } });
    await vi.advanceTimersByTimeAsync(0);
    expect(controller.state.snapshot.flow).toMatchObject({ id: "new-flow", phase: "completed" });

    const finish = controller.action("finish", { flowId: "new-flow" });
    reply({ ...empty(3), flow: flow("completed") });
    await finish;
    expect(controller.state.snapshot.flow).toMatchObject({ id: "flow", phase: "completed" });
    controller.dispose();
  });

  it("keeps pending requests and errors scoped to their own transfer page", async () => {
    const controller = new ApplicationController(new NativeBridge());
    controller.state.available = true;
    window.SnapGetEvent!({ ...empty(1), flow: flow("pin") });
    const confirmation = controller.action("confirmPin", { flowId: "flow", pin: "1234" });
    expect(controller.isFlowBusy("flow")).toBe(true);

    window.SnapGetEvent!({ ...empty(2), links: [shareLink], flow: flow("pin") });
    await vi.advanceTimersByTimeAsync(0);
    expect(sent.map(({ method }) => method)).toEqual(["confirmPin", "receive"]);
    reply({ ...empty(3), flow: { ...flow("receiving"), id: "new-flow" } });
    await vi.advanceTimersByTimeAsync(0);
    expect(controller.isFlowBusy("new-flow")).toBe(false);
    window.SnapGetReceive!({
      version: 1, id: sent[0].id, ok: false, error: { code: "NATIVE_ERROR", message: "Previous transfer failed" },
    });
    await confirmation;
    expect(controller.state.error).toBe("");
    controller.dispose();
  });

  it("keeps a completed result after an invalid link and starts the next share", async () => {
    const controller = new ApplicationController(new NativeBridge());
    controller.state.available = true;
    const invalidLink = shareLink.replace("&opt=1234", "");
    window.SnapGetEvent!({ ...empty(1), links: [invalidLink], flow: flow("completed") });
    await vi.advanceTimersByTimeAsync(0);
    expect(sent).toHaveLength(0);
    expect(controller.state.snapshot.flow?.phase).toBe("completed");

    window.SnapGetEvent!({ ...empty(2), links: [invalidLink, shareLink], flow: flow("completed") });
    await vi.advanceTimersByTimeAsync(0);
    expect(sent.map(({ method }) => method)).toEqual(["receive"]);
    controller.dispose();
  });

  it("ignores an item preview that returns after its share has been replaced", async () => {
    const controller = new ApplicationController(new NativeBridge());
    window.SnapGetEvent!({ ...empty(1), flow: flow("completed") });
    const preview = controller.itemAction("previewItem", 0);
    window.SnapGetEvent!({ ...empty(2), flow: { ...flow("receiving"), id: "new-flow" } });
    reply({ url: "snapget://preview/old-item" });
    expect(await preview).toBeUndefined();
    controller.dispose();
  });

  it("offers a manual retry after an automatic start fails without repeating the request", async () => {
    const controller = new ApplicationController(new NativeBridge());
    controller.state.available = true;
    window.SnapGetEvent!({ ...empty(1), links: [shareLink] });
    await vi.advanceTimersByTimeAsync(0);
    window.SnapGetReceive!({
      version: 1, id: sent[0].id, ok: false, error: { code: "NATIVE_ERROR", message: "Unable to start" },
    });
    await vi.waitFor(() => expect(controller.state.linkAwaitingRetry).toBe(shareLink));
    window.SnapGetEvent!({ ...empty(2), links: [shareLink] });
    await vi.advanceTimersByTimeAsync(0);
    expect(sent.map(({ method }) => method)).toEqual(["receive"]);
    expect(controller.state.error).toContain("Unable to start");
    controller.dispose();
  });

  it("does not duplicate a share delivered while the in-app scanner is open", async () => {
    const controller = new ApplicationController(new NativeBridge());
    controller.state.available = true;
    const scan = controller.scan();
    window.SnapGetEvent!({ ...empty(1), links: [shareLink] });
    await vi.advanceTimersByTimeAsync(0);
    expect(sent.map(({ method }) => method)).toEqual(["scanShareLink"]);
    reply({ text: shareLink });
    await vi.advanceTimersByTimeAsync(0);
    expect(sent.at(-1)?.method).toBe("receive");
    reply({ ...empty(2), links: [shareLink], flow: flow("receiving") });
    await vi.advanceTimersByTimeAsync(0);
    expect(sent.at(-1)?.method).toBe("dismissLink");
    reply({ ...empty(3), flow: flow("receiving") });
    await scan;
    expect(sent.map(({ method }) => method)).toEqual(["scanShareLink", "receive", "dismissLink"]);
    controller.dispose();
  });

  it("returns a temporary notice and leaves the scanner ready after cancellation", async () => {
    const controller = new ApplicationController(new NativeBridge());
    const scan = controller.scan();
    window.SnapGetReceive!({
      version: 1, id: sent[0].id, ok: false,
      error: { code: "SCAN_CANCELED", message: "QR scan was canceled." },
    });
    await expect(scan).resolves.toBe("QR scan was canceled.");
    expect(controller.state.error).toBe("");
    expect(controller.state.scanning).toBe(false);
    controller.dispose();
  });

  it("keeps camera permission errors visible", async () => {
    const controller = new ApplicationController(new NativeBridge());
    const scan = controller.scan();
    window.SnapGetReceive!({
      version: 1, id: sent[0].id, ok: false,
      error: { code: "CAMERA_DENIED", message: "Allow camera access in system settings." },
    });
    await expect(scan).resolves.toBeUndefined();
    expect(controller.state.error).toContain("Allow camera access in system settings.");
    controller.dispose();
  });

  it("releases its event receiver when the page closes", () => {
    const controller = new ApplicationController(new NativeBridge());
    const receiver = window.SnapGetEvent!;
    controller.dispose();
    receiver({ ...empty(7), flow: flow("sending") });
    expect(controller.state.snapshot.flow).toBeUndefined();
    expect(window.SnapGetEvent).toBeUndefined();
  });

  it("validates a pasted share link before contacting the native receiver", async () => {
    const controller = new ApplicationController(new NativeBridge());
    await controller.receiveLink("https://example.com/");
    expect(sent).toHaveLength(0);
    expect(controller.state.error).toContain("Invalid share link");
    controller.dispose();
  });
});

describe("result handling", () => {
  const file = { handle: "handle", filename: "document.pdf", contentType: "application/pdf", sizeBytes: 5 };
  it("uses the same preview list for images and ordinary files", () => {
    expect(outboundFiles({ id: "images", type: "image", images: [file], ignored: 0 })).toEqual([file]);
    expect(outboundFiles({ id: "files", type: "file", files: [file], ignored: 0 })).toEqual([file]);
    expect(outboundFiles({ id: "text", type: "text", text: "hello", ignored: 0 })).toEqual([]);
  });
  it.each([
    ["image/heic", "photo-o"], ["video/mp4", "video-o"], ["audio/mpeg", "music-o"],
    ["application/zip", "bag-o"], ["text/plain", "notes-o"], ["application/pdf", "description-o"],
  ])("provides an icon for %s when a preview is unavailable", (contentType, icon) => {
    expect(outboundFileIcon({ ...file, filename: "document", contentType })).toBe(icon);
  });
  it.each(["checking", "connecting", "pin", "sending", "receiving"] as const)("requires cancellation during %s", (phase) => {
    expect(isTransferActive(flow(phase))).toBe(true);
  });
  it.each(["completed", "partial", "failed", "canceled"] as const)("allows finishing during %s", (phase) => {
    expect(isTransferActive(flow(phase))).toBe(false);
  });
  it("preserves completed counts alongside failed items", () => {
    expect(receiveSummary([
      { index: 0, type: "text", status: "completed", completed: 5, total: 5 },
      { index: 1, type: "file", status: "failed", completed: 2, total: 10 },
    ])).toEqual({ completed: 1, total: 2, bytes: 7, size: 15 });
  });
  it("gates file batches while keeping legacy text, link and image sends compatible", () => {
    expect(OUTBOUND_FEATURE_DEPENDENCIES).toEqual({
      text: [], link: [], image: [], file: [PC_FEATURES.fileUpload],
    });
  });
  it.each(["PC_FEATURE_UNSUPPORTED", "PC_FEATURE_QUERY_FAILED"])("allows a safe retry for %s", (errorCode) => {
    expect(isFeatureQueryFailure({ ...flow("failed"), errorCode })).toBe(true);
  });
  it("keeps duplicate-delivery confirmation for transfer failures", () => {
    expect(isFeatureQueryFailure({ ...flow("failed"), errorCode: "HTTP_REQUEST_FAILED" })).toBe(false);
  });
  it.each(["javascript:alert(1)", "file:///secret", "intent://app", "https://user:password@example.com"])("rejects unsafe external URL %s", (url) => {
    expect(() => safeExternalLink(url)).toThrow();
  });
  it("accepts standard web URLs", () => {
    expect(safeExternalLink("https://example.com")).toBe("https://example.com/");
  });
  it("puts a restrictive CSP before untrusted HTML", () => {
    const document = htmlPreviewDocument("<script>alert(1)</script>");
    expect(document.indexOf("default-src 'none'")).toBeLessThan(document.indexOf("<script>"));
    expect(document).toContain("form-action 'none'");
    expect(document).toContain("base-uri 'none'");
  });
});
