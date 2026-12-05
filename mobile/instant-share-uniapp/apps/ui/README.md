<!--
Purpose: Keep browser development distinct from native feature validation.
Author: GPT-6 (Codex)
Created: 2026-12-05
-->
# 功能 UI

在 workspace 根运行 `pnpm dev`。标准 Vue 3 页面运行于浏览器 DOM 或 App 内嵌 WebView，基础样式位于 `src/style.css`；功能验收前不接入 Vant。

`NativeBridge` 按请求 ID 关联响应并管理超时和释放。浏览器不具备原生能力时明确报错，不使用假设备或假传输结果。

`ApplicationController` 管理页面桥接订阅、原生可用状态和快照版本，拒绝旧请求响应覆盖较新的进度事件。`App.vue` 展示引导、待发送分享、设备选择、PIN、信任管理和统一接收卡片列表。单项、多项使用同一页面；重试、复制、分享等操作均按单项执行，失败/取消不隐藏已完成项。

外部链接仅允许标准 HTTP(S)。富文本使用无脚本、无网络、无表单的隔离 iframe；图片预览通过原生返回的 FileProvider URI。页面不接收私钥或任意文件路径。

`pnpm build` 以相对路径生成可内置的离线资源。网络、密钥、文件和会话逻辑不写入组件。
