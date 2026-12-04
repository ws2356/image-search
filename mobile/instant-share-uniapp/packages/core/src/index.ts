/**
 * Purpose: Share the mobile UI's native capability contract without platform dependencies.
 * Author: GPT-6 (Codex)
 * Created: 2026-12-05
 */
export const BRIDGE_VERSION = 1;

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
