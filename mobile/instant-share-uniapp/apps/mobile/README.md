<!--
Purpose: Document the App container boundary and its native validation requirement.
Author: GPT-6 (Codex)
Created: 2026-12-05
-->
# uni-app 外壳

在 workspace 根运行 `pnpm build`，先构建并嵌入 UI，再编译外壳。不要单独编译尚未生成 `src/hybrid/html` 的干净工程。

`pages/index.nvue` 使用实时 `@onPostMessage`，通过同一个 WebView 的 `evalJS` 返回 JSON 响应。源码只加载包内 UI；普通 `@message` 不用于实时传输。

AppID `__UNI__9EE898B` 与 Android 包名 `net.boldman.snapget` 已配置。当前 App 资源可编译，但尚未生成安装包，也未证明基座 / 原生插件 / 发行包可运行；验证范围以根目录实施记录为准。
