<!--
Purpose: Define the platform-independent boundary for protocol and session logic.
Author: GPT-6 (Codex)
Created: 2026-12-05
-->
# Core

本包供 UI 和外壳共享协议契约与纯决策函数，不依赖 Vue、浏览器 DOM 或平台 SDK。原生能力通过明确接口注入。

`application.ts` 定义原生快照、设备、载荷、收发状态及逐项结果，提供传输活跃状态、结果进度汇总、外部链接限制和 HTML 预览隔离文档。Android 平台控制器负责实际会话，Core 不重复实现平台 I/O。

`PC_FEATURES` 与 `OUTBOUND_FEATURE_DEPENDENCIES` 定义发送所需的电脑能力；普通文件及混合附件批次依赖 `mobile_to_pc.file_upload`，纯图文没有此依赖。`checking` 是可取消的活跃状态，`PC_FEATURE_UNSUPPORTED` 与 `PC_FEATURE_QUERY_FAILED` 分别表示需更新电脑端及查询失败。这两类错误允许直接重试，页面只呈现原生结果，不查询网络或比较版本号。

在 workspace 根运行 `pnpm test` 和 `pnpm typecheck`。测试只替换网络、存储、时钟等外部边界。
