/**
 * Purpose: Verify unified receive-list state transitions and per-item recovery.
 * Author: GPT-6 (Codex)
 * Created: 2026-12-05
 */
import { describe, expect, it } from "vitest";
import {
  createReceiveSession,
  getReceiveProgress,
  parseShareManifest,
  transitionReceiveSession,
} from "../packages/core/src";

const manifest = parseShareManifest({
  file_count: 3,
  files: [
    { index: 0, type: "text", content: "note" },
    { index: 1, type: "file", filename: "one.txt", size_bytes: 10 },
    { index: 2, type: "file", filename: "two.txt", size_bytes: 20 },
  ],
});

describe("receive session", () => {
  it("keeps inline content and a single downloadable item in the same list", () => {
    const session = createReceiveSession(parseShareManifest({
      file_count: 2,
      files: [
        { index: 0, type: "text", content: "inline" },
        { index: 1, type: "file", filename: "file.txt" },
      ],
    }));

    expect(session.items.map(({ type, status }) => [type, status])).toEqual([
      ["text", "completed"],
      ["file", "pending"],
    ]);
    expect(getReceiveProgress(session)).toEqual({
      total: 2,
      completed: 1,
      downloading: 0,
      failed: 0,
      pending: 1,
      canceled: 0,
    });
  });

  it("retains successful items when another item fails and retries only that item", () => {
    const downloadingOne = transitionReceiveSession(manifestSession(), { type: "start", index: 1 });
    const completeOne = transitionReceiveSession(downloadingOne, { type: "complete", index: 1 });
    const downloadingTwo = transitionReceiveSession(completeOne, { type: "start", index: 2 });
    const failedTwo = transitionReceiveSession(downloadingTwo, {
      type: "fail", index: 2, message: "network error",
    });
    const retryingTwo = transitionReceiveSession(failedTwo, { type: "start", index: 2 });

    expect(retryingTwo.items.map(({ status }) => status)).toEqual([
      "completed", "completed", "downloading",
    ]);
    expect(retryingTwo.items[2].errorMessage).toBeUndefined();
  });

  it("cancels unfinished work and keeps completed results", () => {
    const downloading = transitionReceiveSession(manifestSession(), { type: "start", index: 1 });
    const canceled = transitionReceiveSession(downloading, { type: "cancel" });

    expect(canceled.items.map(({ status }) => status)).toEqual([
      "completed", "canceled", "canceled",
    ]);
    expect(getReceiveProgress(canceled)).toEqual({
      total: 3,
      completed: 1,
      downloading: 0,
      failed: 0,
      pending: 0,
      canceled: 2,
    });
  });

  it.each([
    { type: "start", index: 0 },
    { type: "complete", index: 1 },
    { type: "fail", index: 2, message: "failed" },
    { type: "start", index: 99 },
  ] as const)("rejects an illegal transition %j", (event) => {
    expect(() => transitionReceiveSession(manifestSession(), event)).toThrow();
  });

  it("rejects events after cancellation and allows repeated cancellation", () => {
    const canceled = transitionReceiveSession(manifestSession(), { type: "cancel" });

    expect(transitionReceiveSession(canceled, { type: "cancel" })).toBe(canceled);
    expect(() => transitionReceiveSession(canceled, { type: "start", index: 1 })).toThrow(
      "Receive session is canceled",
    );
  });
});

function manifestSession() {
  return createReceiveSession(manifest);
}
