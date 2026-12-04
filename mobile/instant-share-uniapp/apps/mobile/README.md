<!--
Purpose: Document the App container boundary and its native validation requirement.
Author: GPT-6 (Codex)
Created: 2026-12-05
-->
# uni-app 外壳

在 workspace 根运行 `pnpm build`，先构建并嵌入 UI，再编译外壳。不要单独编译尚未生成 `src/hybrid/html` 的干净工程。

`pages/index.nvue` 使用实时 `@onPostMessage`，通过同一个 WebView 的 `evalJS` 返回 JSON 响应。源码只加载包内 UI；普通 `@message` 不用于实时传输。

应用 ID 留空供资源构建，正式原生构建必须提供实际配置。当前 App 资源已可编译，尚未证明基座 / 原生插件 / 发行包可运行；验证范围以根目录实施记录为准。
