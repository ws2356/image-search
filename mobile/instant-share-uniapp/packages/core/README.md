<!--
Purpose: Define the platform-independent boundary for protocol and session logic.
Author: GPT-6 (Codex)
Created: 2026-12-05
-->
# Core

本包供 UI 和外壳共享协议契约与纯决策函数，不依赖 Vue、浏览器 DOM 或平台 SDK。原生能力通过明确接口注入。

在 workspace 根运行 `pnpm test` 和 `pnpm typecheck`。测试只替换网络、存储、时钟等外部边界。
