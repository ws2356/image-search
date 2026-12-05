/**
 * Purpose: Share the mobile UI's native capability contract without platform dependencies.
 * Author: GPT-6 (Codex)
 * Created: 2026-12-05
 */
export const BRIDGE_VERSION = 1;
export * from "./application";

export interface NativeStatus {
  available: boolean;
  platform: string;
  message: string;
}

export interface BridgeRequest {
  version: typeof BRIDGE_VERSION;
  id: string;
  method: string;
  params: Record<string, unknown>;
}

export type BridgeResponse =
  | { version: typeof BRIDGE_VERSION; id: string; ok: true; result: unknown }
  | { version: typeof BRIDGE_VERSION; id: string; ok: false; error: { code: string; message: string } };

export interface ShareLink {
  hosts: string[];
  httpPort: number;
  tlsPort: number;
  sessionId: string;
  optCode: string;
  deviceId: string;
}

export type ManifestEntryType = "text" | "html" | "link" | "file";

export interface ManifestEntry {
  index: number;
  type: ManifestEntryType;
  filename: string;
  contentType: string;
  sizeBytes: number;
  content?: string;
}

export interface ShareManifest {
  fileCount: number;
  files: ManifestEntry[];
}

export type ReceiveItemStatus = "pending" | "downloading" | "completed" | "failed" | "canceled";

export interface ReceiveItem extends ManifestEntry {
  status: ReceiveItemStatus;
  errorMessage?: string;
}

export interface ReceiveSession {
  items: ReceiveItem[];
  canceled: boolean;
}

export type ReceiveEvent =
  | { type: "start"; index: number }
  | { type: "complete"; index: number }
  | { type: "fail"; index: number; message: string }
  | { type: "cancel" };

export interface ReceiveProgress {
  total: number;
  completed: number;
  downloading: number;
  failed: number;
  pending: number;
  canceled: number;
}

/** Reject malformed messages before they reach the native dispatcher. */
export function parseBridgeRequest(value: unknown): BridgeRequest {
  if (!value || typeof value !== "object") throw new Error("Invalid bridge request");
  const request = value as Record<string, unknown>;
  if (
    request.version !== BRIDGE_VERSION ||
    typeof request.id !== "string" || !request.id || request.id.length > 128 ||
    typeof request.method !== "string" || !request.method || request.method.length > 64 ||
    !request.params || typeof request.params !== "object" || Array.isArray(request.params)
  ) throw new Error("Invalid bridge request");
  return request as unknown as BridgeRequest;
}

/** Parse only the existing SnapGet share URL contract. */
export function parseShareLink(value: string): ShareLink {
  let url: URL;
  try {
    url = new URL(value);
  } catch {
    throw new Error("Invalid share link");
  }

  if (
    url.protocol !== "https:" ||
    url.hostname.toLowerCase() !== "dl.boldman.net" ||
    url.pathname.toLowerCase() !== "/share"
  ) throw new Error("Invalid share link");

  const httpPort = parsePort(url.searchParams.get("p"));
  const tlsPort = parsePort(url.searchParams.get("sp"));
  const sessionId = url.searchParams.get("sid")?.trim() ?? "";
  const optCode = url.searchParams.get("opt")?.trim() ?? "";
  const hosts = [...new Set((url.searchParams.get("ips") ?? "")
    .split(",").map((host) => host.trim()).filter(Boolean))];

  if (!hosts.length || !sessionId || !optCode) throw new Error("Invalid share link");
  return {
    hosts,
    httpPort,
    tlsPort,
    sessionId,
    optCode,
    deviceId: url.searchParams.get("did")?.trim() ?? "",
  };
}

/** Validate a PC manifest and preserve its item order for the unified result list. */
export function parseShareManifest(value: unknown): ShareManifest {
  if (!isRecord(value) || !Array.isArray(value.files)) {
    throw new Error("Invalid share manifest");
  }
  const fileCount = value.file_count;
  if (
    typeof fileCount !== "number" ||
    !Number.isSafeInteger(fileCount) ||
    fileCount < 1 ||
    fileCount !== value.files.length
  ) throw new Error("Invalid share manifest");

  const seenIndices = new Set<number>();
  const files = value.files.map((raw): ManifestEntry => {
    if (!isRecord(raw)) throw new Error("Invalid share manifest");
    const { index, type } = raw;
    const contentType = typeof raw.content_type === "string" ? raw.content_type : "";
    const filename = typeof raw.filename === "string" ? raw.filename : "";
    const sizeBytes = raw.size_bytes === undefined ? 0 : raw.size_bytes;

    if (
      typeof index !== "number" ||
      !Number.isSafeInteger(index) ||
      index < 0 ||
      seenIndices.has(index) ||
      !isManifestEntryType(type) ||
      typeof sizeBytes !== "number" ||
      !Number.isSafeInteger(sizeBytes) ||
      sizeBytes < 0 ||
      (raw.filename !== undefined && typeof raw.filename !== "string") ||
      (raw.content_type !== undefined && typeof raw.content_type !== "string")
    ) throw new Error("Invalid share manifest");

    const hasContent = raw.content !== undefined;
    if (hasContent && typeof raw.content !== "string") {
      throw new Error("Invalid share manifest");
    }
    if (type === "file" ? hasContent : !hasContent) {
      throw new Error("Invalid share manifest");
    }

    seenIndices.add(index);
    return {
      index,
      type,
      filename,
      contentType,
      sizeBytes,
      ...(hasContent ? { content: raw.content as string } : {}),
    };
  });

  return { fileCount, files };
}

/** Initialize inline entries as ready and downloadable entries as pending. */
export function createReceiveSession(manifest: ShareManifest): ReceiveSession {
  return {
    canceled: false,
    items: manifest.files.map((entry) => ({
      ...entry,
      status: entry.type === "file" ? "pending" : "completed",
    })),
  };
}

/** Apply one legal download transition without mutating the prior session. */
export function transitionReceiveSession(
  session: ReceiveSession,
  event: ReceiveEvent,
): ReceiveSession {
  if (event.type === "cancel") {
    if (session.canceled) return session;
    return {
      canceled: true,
      items: session.items.map((item) =>
        item.status === "pending" || item.status === "downloading"
          ? { ...item, status: "canceled", errorMessage: undefined }
          : item,
      ),
    };
  }
  if (session.canceled) throw new Error("Receive session is canceled");

  const itemIndex = session.items.findIndex((item) => item.index === event.index);
  if (itemIndex < 0) throw new Error("Unknown receive item");
  const item = session.items[itemIndex];
  let updated: ReceiveItem;

  if (event.type === "start" && (item.status === "pending" || item.status === "failed")) {
    updated = { ...item, status: "downloading", errorMessage: undefined };
  } else if (event.type === "complete" && item.status === "downloading") {
    updated = { ...item, status: "completed", errorMessage: undefined };
  } else if (event.type === "fail" && item.status === "downloading") {
    updated = { ...item, status: "failed", errorMessage: event.message };
  } else {
    throw new Error(`Invalid receive transition: ${item.status} -> ${event.type}`);
  }

  const items = [...session.items];
  items[itemIndex] = updated;
  return { ...session, items };
}

/** Count each item status for a compact aggregate progress display. */
export function getReceiveProgress(session: ReceiveSession): ReceiveProgress {
  return session.items.reduce<ReceiveProgress>((progress, item) => {
    progress.total += 1;
    progress[item.status === "completed" ? "completed" :
      item.status === "downloading" ? "downloading" :
        item.status === "failed" ? "failed" :
          item.status === "canceled" ? "canceled" : "pending"] += 1;
    return progress;
  }, { total: 0, completed: 0, downloading: 0, failed: 0, pending: 0, canceled: 0 });
}

function parsePort(value: string | null): number {
  if (!value || !/^\d+$/.test(value)) throw new Error("Invalid share link");
  const port = Number(value);
  if (!Number.isSafeInteger(port) || port < 1 || port > 65535) {
    throw new Error("Invalid share link");
  }
  return port;
}

function isRecord(value: unknown): value is Record<string, unknown> {
  return value !== null && typeof value === "object" && !Array.isArray(value);
}

function isManifestEntryType(value: unknown): value is ManifestEntryType {
  return value === "text" || value === "html" || value === "link" || value === "file";
}
