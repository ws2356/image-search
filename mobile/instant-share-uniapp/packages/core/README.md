<!--
Purpose: Define the platform-independent boundary for protocol and session logic.
Author: GPT-6 (Codex)
Created: 2026-12-05
-->
# Core

本包供 UI 和外壳共享协议契约与纯决策函数，不依赖 Vue、浏览器 DOM 或平台 SDK。原生能力通过明确接口注入。

`application.ts` 定义原生快照、设备、载荷、收发状态及逐项结果，提供传输活跃状态、结果进度汇总、外部链接限制和 HTML 预览隔离文档。Android 平台控制器负责实际会话，Core 不重复实现平台 I/O。

在 workspace 根运行 `pnpm test` 和 `pnpm typecheck`。测试只替换网络、存储、时钟等外部边界。
