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

export interface OutboundFile {
  handle: string;
  filename: string;
  contentType: string;
  sizeBytes: number;
  previewUrl?: string;
  previewText?: string;
}

export interface OutboundPayload {
  id: string;
  type: "text" | "link" | "image" | "file";
  text?: string;
  images?: OutboundFile[];
  files?: OutboundFile[];
  ignored: number;
}

/** Present both image batches and document batches through the same preview list. */
export function outboundFiles(payload: OutboundPayload): OutboundFile[] {
  return payload.files ?? payload.images ?? [];
}

/** Fall back to a type icon when content cannot be previewed locally. */
export function outboundFileIcon(file: OutboundFile): string {
  const mime = file.contentType.toLowerCase();
  if (mime.startsWith("image/")) return "photo-o";
  if (mime.startsWith("video/")) return "video-o";
  if (mime.startsWith("audio/")) return "music-o";
  if (mime === "application/pdf" || /\.pdf$/i.test(file.filename)) return "description-o";
  if (/zip|compressed|archive|tar|rar|7z/.test(mime) || /\.(zip|7z|rar|tar|gz)$/i.test(file.filename)) return "bag-o";
  if (/text|json|xml|document|sheet|presentation/.test(mime)) return "notes-o";
  return "other-pay";
}

export const PC_FEATURES = { fileUpload: "mobile_to_pc.file_upload" } as const;
export type PcFeature = typeof PC_FEATURES[keyof typeof PC_FEATURES];
export type FeatureQueryErrorCode = "PC_FEATURE_UNSUPPORTED" | "PC_FEATURE_QUERY_FAILED";

/** Native senders check these dependencies for every attempt, including trusted peers. */
export const OUTBOUND_FEATURE_DEPENDENCIES: Record<OutboundPayload["type"], readonly PcFeature[]> = {
  text: [], link: [], image: [], file: [PC_FEATURES.fileUpload],
};

export type FlowPhase = "checking" | "connecting" | "pin" | "sending" | "receiving" | "completed" | "partial" | "failed" | "canceled";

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
  errorCode?: string;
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
  return !!flow && ["checking", "connecting", "pin", "sending", "receiving"].includes(flow.phase);
}

/** These failures happen before pairing or upload and can be retried without duplicate delivery. */
export function isFeatureQueryFailure(flow: TransferFlow | undefined): boolean {
  return isFeatureQueryError(flow?.errorCode);
}

/** Keep compatibility error codes at the bridge boundary and show their user-facing message. */
export function isFeatureQueryError(code: string | undefined): code is FeatureQueryErrorCode {
  return code === "PC_FEATURE_UNSUPPORTED" || code === "PC_FEATURE_QUERY_FAILED";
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
    throw new Error("Only HTTP and HTTPS links can be opened.");
  }
  return url.href;
}

/** Render untrusted HTML in a separate opaque origin with no scripts, network or forms. */
export function htmlPreviewDocument(content: string): string {
  return `<meta http-equiv="Content-Security-Policy" content="default-src 'none'; style-src 'unsafe-inline'; img-src data:; form-action 'none'; base-uri 'none'"><meta name="viewport" content="width=device-width,initial-scale=1"><style>body{font:16px system-ui;overflow-wrap:anywhere}img{max-width:100%}</style>${content}`;
}
