<!--
Purpose: Keep browser development distinct from native feature validation.
Author: GPT-6 (Codex)
Created: 2026-12-05
-->
# 功能 UI

在 workspace 根运行 `pnpm dev`。标准 Vue 3 页面运行于浏览器 DOM 或 App 内嵌 WebView，基础样式位于 `src/style.css`；功能验收前不接入 Vant。

`NativeBridge` 按请求 ID 关联响应并管理超时和释放。浏览器不具备原生能力时明确报错，不使用假设备或假传输结果。

`pnpm build` 以相对路径生成可内置的离线资源。网络、密钥、文件和会话逻辑不写入组件。
