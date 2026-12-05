/**
 * Purpose: Keep native session snapshots and page actions consistent across the message bridge.
 * Author: GPT-6 (Codex)
 * Created: 2026-12-05
 */
export interface Peer {
  deviceId: string;
  name: string;
  endpointId: string;
}

export interface DiscoveredDevice {
  id: string;
  deviceId: string;
  name: string;
  hosts: string[];
  httpPort: number;
  tlsPort: number;
  version: string;
}

export interface OutboundPayload {
  id: string;
  type: "text" | "link" | "image";
  text?: string;
  images?: { handle: string; filename: string; contentType: string; sizeBytes: number }[];
  ignored: number;
}

export type FlowPhase = "connecting" | "pin" | "sending" | "receiving" | "completed" | "partial" | "failed" | "canceled";

export interface ReceivedItem {
  index: number;
  type: "file" | "text" | "html" | "link";
  filename?: string;
  content_type?: string;
  size_bytes?: number;
  content?: string;
  status: "pending" | "downloading" | "completed" | "failed" | "canceled";
  handle?: string;
  completed: number;
  total: number;
  error?: string;
}

export interface TransferFlow {
  id: string;
  mode: "send" | "receive";
  phase: FlowPhase;
  name: string;
  message: string;
  completed: number;
  total: number;
  sentItems?: number;
  itemCount?: number;
  trustInvalid?: boolean;
  items: ReceivedItem[];
}

export interface ApplicationSnapshot {
  revision: number;
  hasSucceeded: boolean;
  peers: Peer[];
  devices: DiscoveredDevice[];
  inbox: OutboundPayload[];
  links: string[];
  entryError: string;
  flow?: TransferFlow;
}

export type NativeEvent =
  | ApplicationSnapshot
  | { event: "discovery"; detail: { type: "devices"; devices: DiscoveredDevice[]; error: string } }
  | { event: "back" };

/** Require an explicit user action before leaving a running transfer. */
export function isTransferActive(flow: TransferFlow | undefined): boolean {
  return !!flow && ["connecting", "pin", "sending", "receiving"].includes(flow.phase);
}

/** Aggregate item progress without discarding successful results after partial failure. */
export function receiveSummary(items: ReceivedItem[]): { completed: number; total: number; bytes: number; size: number } {
  return {
    completed: items.filter((item) => item.status === "completed").length,
    total: items.length,
    bytes: items.reduce((sum, item) => sum + item.completed, 0),
    size: items.reduce((sum, item) => sum + Math.max(0, item.total), 0),
  };
}

/** Open only standard web URLs through the external browser. */
export function safeExternalLink(value: string): string {
  const url = new URL(value);
  if (!["https:", "http:"].includes(url.protocol) || url.username || url.password) {
    throw new Error("仅支持打开 HTTP 或 HTTPS 链接。");
  }
  return url.href;
}

/** Render untrusted HTML in a separate opaque origin with no scripts, network or forms. */
export function htmlPreviewDocument(content: string): string {
  return `<meta http-equiv="Content-Security-Policy" content="default-src 'none'; style-src 'unsafe-inline'; img-src data:; form-action 'none'; base-uri 'none'"><meta name="viewport" content="width=device-width,initial-scale=1"><style>body{font:16px system-ui;overflow-wrap:anywhere}img{max-width:100%}</style>${content}`;
}
