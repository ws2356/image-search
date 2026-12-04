/**
 * Purpose: Keep malformed WebView requests outside the native capability boundary.
 * Author: GPT-6 (Codex)
 * Created: 2026-12-05
 */
import { describe, expect, it } from "vitest";
import { parseBridgeRequest } from "../packages/core/src";

describe("native request validation", () => {
  it("accepts a versioned request with object parameters", () => {
    const request = { version: 1, id: "request-1", method: "status", params: {} };
    expect(parseBridgeRequest(request)).toEqual(request);
  });

  it.each([null, [], {}, { version: 2, id: "request-1", method: "status", params: {} },
    { version: 1, id: "", method: "status", params: {} },
    { version: 1, id: "request-1", method: "status", params: [] }])(
    "rejects malformed or unsupported request %j",
    (request) => expect(() => parseBridgeRequest(request)).toThrow("Invalid bridge request"),
  );
});
