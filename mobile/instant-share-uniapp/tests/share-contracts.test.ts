/**
 * Purpose: Keep share-link and manifest parsing aligned with the existing PC contract.
 * Author: GPT-6 (Codex)
 * Created: 2026-12-05
 */
import { describe, expect, it } from "vitest";
import { parseShareLink, parseShareManifest } from "../packages/core/src";

describe("PC share links", () => {
  it("parses separate HTTP and TLS ports and removes duplicate hosts", () => {
    expect(parseShareLink(
      "https://dl.boldman.net/share?ips=192.168.1.2%2C192.168.1.2%2C%3A%3A1&p=8080&sp=9443&sid=session&opt=1234&did=device",
    )).toEqual({
      hosts: ["192.168.1.2", "::1"],
      httpPort: 8080,
      tlsPort: 9443,
      sessionId: "session",
      optCode: "1234",
      deviceId: "device",
    });
  });

  it.each([
    "http://dl.boldman.net/share?ips=127.0.0.1&p=80&sp=443&sid=s&opt=o",
    "https://example.com/share?ips=127.0.0.1&p=80&sp=443&sid=s&opt=o",
    "https://dl.boldman.net/share?ips=127.0.0.1&p=0&sp=443&sid=s&opt=o",
    "https://dl.boldman.net/share?ips=127.0.0.1&p=80&sp=65536&sid=s&opt=o",
    "https://dl.boldman.net/share?ips=&p=80&sp=443&sid=s&opt=o",
    "https://dl.boldman.net/share?ips=127.0.0.1&p=80&sp=443&sid=&opt=o",
  ])("rejects unsupported or incomplete URL %s", (url) => {
    expect(() => parseShareLink(url)).toThrow("Invalid share link");
  });
});

describe("PC share manifests", () => {
  it("parses inline and downloadable entries for one unified list", () => {
    expect(parseShareManifest({
      file_count: 2,
      files: [
        { index: 0, type: "text", content: "hello", content_type: "text/plain" },
        { index: 1, type: "file", filename: "report.pdf", size_bytes: 42, content_type: "application/pdf" },
      ],
    })).toEqual({
      fileCount: 2,
      files: [
        {
          index: 0,
          type: "text",
          filename: "",
          contentType: "text/plain",
          sizeBytes: 0,
          content: "hello",
        },
        {
          index: 1,
          type: "file",
          filename: "report.pdf",
          contentType: "application/pdf",
          sizeBytes: 42,
        },
      ],
    });
  });

  it.each([
    null,
    {},
    { file_count: 0, files: [] },
    { file_count: 2, files: [{ index: 0, type: "text", content: "one" }] },
    { file_count: 1, files: [{ index: 0, type: "other", content: "x" }] },
    { file_count: 1, files: [{ index: 0, type: "file", content: "unexpected" }] },
    { file_count: 1, files: [{ index: 0, type: "link" }] },
    { file_count: 2, files: [
      { index: 0, type: "text", content: "a" },
      { index: 0, type: "text", content: "b" },
    ] },
    { file_count: 1, files: [{ index: -1, type: "file" }] },
    { file_count: 1, files: [{ index: 0, type: "file", size_bytes: -1 }] },
  ])("rejects malformed manifest %j", (manifest) => {
    expect(() => parseShareManifest(manifest)).toThrow("Invalid share manifest");
  });
});
