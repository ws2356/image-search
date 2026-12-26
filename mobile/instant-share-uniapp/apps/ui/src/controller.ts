/**
 * Purpose: Coordinate page requests and native snapshots without placing session logic in views.
 * Author: GPT-6 (Codex)
 * Created: 2026-12-05
 */
import { reactive, watch } from "vue";
import { parseShareLink, safeExternalLink, type ApplicationSnapshot, type DiscoveredDevice, type NativeEvent } from "@snapget/core";
import { NativeBridge, NativeRequestError } from "./native";

/** Own one page's bridge subscription; the Android controller owns the underlying transfer. */
export class ApplicationController {
  readonly state = reactive({
    available: false,
    error: "",
    discoveryError: "",
    searching: false,
    busy: false,
    scanning: false,
    startingReceive: false,
    preparingContent: false,
    linkAwaitingRetry: "",
    selectedPayloadId: "",
    snapshot: {
      revision: 0, hasSucceeded: false, peers: [], devices: [], inbox: [], links: [], entryError: "",
    } as ApplicationSnapshot,
  });
  onBack: () => void = () => {};
  private unsubscribe: () => void;
  private stopAutoReceive: () => void;
  private searchTimer?: ReturnType<typeof setTimeout>;
  private pendingActions = 0;
  private readonly pendingByFlow = reactive(new Map<string, number>());
  private readonly attemptedLinks = reactive(new Set<string>());

  constructor(private readonly bridge: NativeBridge) {
    this.unsubscribe = bridge.subscribe((event) => this.receive(event));
    this.stopAutoReceive = watch(
      () => ({
        links: [...this.state.snapshot.links],
        link: this.state.snapshot.links.find((candidate) => !this.attemptedLinks.has(candidate)),
        ready: this.state.available && !this.state.startingReceive && !this.state.scanning && !this.state.preparingContent,
      }),
      async ({ links, link, ready }) => {
        for (const attempted of this.attemptedLinks) {
          if (!links.includes(attempted)) this.attemptedLinks.delete(attempted);
        }
        if (!links.includes(this.state.linkAwaitingRetry)) this.state.linkAwaitingRetry = "";
        if (!ready || !link || this.attemptedLinks.has(link)) return;
        this.attemptedLinks.add(link);
        if (!await this.receiveLink(link) && this.state.snapshot.links.includes(link)) {
          this.state.linkAwaitingRetry = link;
        }
      },
    );
  }

  async connect(): Promise<void> {
    try {
      const status = await this.bridge.request<{ available: boolean; message: string }>("status");
      if (!status.available) {
        this.state.available = false;
        throw new Error(status.message);
      }
      this.apply(await this.bridge.request<ApplicationSnapshot>("snapshot"));
      this.state.available = true;
    } catch (error) {
      this.state.error = message(error);
    }
  }

  async discover(): Promise<void> {
    this.state.searching = true;
    this.state.discoveryError = "";
    clearTimeout(this.searchTimer);
    if (!await this.action("discover")) {
      this.state.searching = false;
      return;
    }
    this.searchTimer = setTimeout(() => { this.state.searching = false; }, 10_000);
  }

  async scan(): Promise<string | undefined> {
    if (this.state.scanning || this.state.startingReceive || this.state.preparingContent) return;
    this.state.scanning = true;
    this.state.error = "";
    try {
      const result = await this.bridge.request<{ text: string }>("scanShareLink", {}, 300_000);
      await this.receiveLink(result.text);
    } catch (error) {
      if (error instanceof NativeRequestError && error.code === "SCAN_CANCELED") return error.userMessage;
      this.state.error = message(error);
    } finally {
      this.state.scanning = false;
    }
  }

  async receiveLink(link: string): Promise<boolean> {
    if (this.state.startingReceive) return false;
    this.state.startingReceive = true;
    this.state.error = "";
    try {
      const parsed = parseShareLink(link);
      if (!await this.action("receive", { link: parsed })) return false;
      return !this.state.snapshot.links.includes(link) || await this.action("dismissLink", { link });
    } catch (error) {
      this.state.error = message(error);
      return false;
    } finally {
      this.state.startingReceive = false;
    }
  }

  async send(payloadId: string, device: DiscoveredDevice): Promise<void> {
    await this.action("send", { payloadId, device });
  }

  /** System pickers and explicit clipboard reads fill the same native inbox as incoming shares. */
  async selectContent(source: "photos" | "files" | "clipboard"): Promise<void> {
    if (this.state.busy || this.state.snapshot.inbox.length) return;
    this.state.preparingContent = true;
    try {
      await this.action("selectContent", { source });
    } finally {
      this.state.preparingContent = false;
    }
  }

  /** Allow Android Back to return from settings or dismiss an open dialog before leaving the app. */
  async setOverlayOpen(open: boolean): Promise<void> {
    try { await this.bridge.request("setOverlayOpen", { open }); }
    catch (error) { this.state.error = message(error); }
  }

  async openLink(value: string): Promise<void> {
    try {
      await this.bridge.request("openLink", { url: safeExternalLink(value) });
    } catch (error) { this.state.error = message(error); }
  }

  async itemAction(method: "copyItem" | "shareItem" | "previewItem", index: number): Promise<{ url: string } | undefined> {
    const flowId = this.state.snapshot.flow?.id;
    try {
      const result = await this.bridge.request<{ url: string }>(method, { flowId, index });
      if (this.state.snapshot.flow?.id === flowId) return result;
    } catch (error) {
      if (this.state.snapshot.flow?.id === flowId) this.state.error = message(error);
    }
  }

  async action(method: string, params: Record<string, unknown> = {}): Promise<boolean> {
    const visibleFlowId = this.state.snapshot.flow?.id;
    const flowId = typeof params.flowId === "string" ? params.flowId : undefined;
    if (flowId) this.pendingByFlow.set(flowId, (this.pendingByFlow.get(flowId) ?? 0) + 1);
    this.state.error = "";
    this.pendingActions++;
    this.state.busy = true;
    try {
      this.apply(await this.bridge.request<ApplicationSnapshot>(method, params, 300_000));
      return true;
    } catch (error) {
      if (this.state.snapshot.flow?.id === visibleFlowId) this.state.error = message(error);
      return false;
    } finally {
      this.state.busy = --this.pendingActions > 0;
      if (flowId) {
        const remaining = (this.pendingByFlow.get(flowId) ?? 1) - 1;
        if (remaining) this.pendingByFlow.set(flowId, remaining);
        else this.pendingByFlow.delete(flowId);
      }
    }
  }

  isFlowBusy(flowId: string): boolean {
    return this.pendingByFlow.has(flowId);
  }

  dispose(): void {
    clearTimeout(this.searchTimer);
    this.stopAutoReceive();
    this.unsubscribe();
    this.bridge.dispose();
  }

  private receive(event: NativeEvent): void {
    if ("event" in event) {
      if (event.event === "back") this.onBack();
      else {
        this.state.snapshot.devices = event.detail.devices;
        this.state.discoveryError = event.detail.error;
        if (event.detail.devices.length || event.detail.error) this.state.searching = false;
      }
    } else this.apply(event);
  }

  private apply(snapshot: ApplicationSnapshot): void {
    if (snapshot.revision < this.state.snapshot.revision) return;
    if (snapshot.flow?.id !== this.state.snapshot.flow?.id) this.state.error = "";
    const previousIds = new Set(this.state.snapshot.inbox.map((payload) => payload.id));
    const newest = snapshot.inbox.filter((payload) => !previousIds.has(payload.id)).at(-1);
    if (newest) {
      this.state.selectedPayloadId = newest.id;
      this.state.error = "";
    }
    else if (!snapshot.inbox.some((payload) => payload.id === this.state.selectedPayloadId)) {
      this.state.selectedPayloadId = snapshot.inbox.at(-1)?.id ?? "";
    }
    this.state.snapshot = snapshot;
  }
}

function message(error: unknown): string {
  return error instanceof Error ? error.message : String(error);
}
