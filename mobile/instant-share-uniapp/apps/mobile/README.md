<!--
Purpose: Document the App container boundary and its native validation requirement.
Author: GPT-6 (Codex)
Created: 2026-12-05
-->
# uni-app 外壳

在 workspace 根运行 `pnpm build`，先构建并嵌入 UI，再编译外壳。不要单独编译尚未生成 `src/hybrid/html` 的干净工程。

`pages/index.nvue` 使用实时 `@onPostMessage`，通过同一个 WebView 的 `evalJS` 返回 JSON 响应。源码只加载包内 UI；普通 `@message` 不用于实时传输。

外壳加载 `SnapGet-Native` 插件，转发显式请求并订阅原生快照/发现事件。显示时同步快照，无会话时恢复发现；隐藏时释放发现资源，卸载时解绑订阅。返回键通知页面取消或退出当前分享；进行中取消需要 Vant Dialog 确认。二维码通过 `uni.scanCode` 调用相机，原生收发会话由 Android 平台模块持有。

AppID `__UNI__9EE898B` 与 Android 包名 `net.boldman.snapget` 已配置。已使用 DCloud 5.38 编译资源和完整 Android APK，并在模拟器验证真实桥、冷热启动及双向传输；发行包保持关闭 WebView 调试。验证范围以根目录实施记录为准。iOS 本轮不实施。
