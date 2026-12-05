<!--
Purpose: Document the DCloud host boundary and the remaining installable-app acceptance work.
Author: GPT-6 (Codex)
Created: 2026-12-05
-->
# SnapGet Android 宿主

本模块打包 DCloud Android 离线运行时、uni-app 资源、本地 Vue UI 和项目原生能力。AppID、包名、版本从 `apps/mobile/src/manifest.json` 读取；debug / release 使用登记 AppKey 的同一签名身份。

`SnapGetEntry` 接收启动、`ACTION_SEND`、`ACTION_SEND_MULTIPLE` 和精确的 `https://dl.boldman.net/share` 链接，先在后台读取临时授权的输入，再启动 DCloud。`SnapGetModule` 通过 `SnapGet-Native` 的 request / subscribe / unsubscribe 接口适配平台控制器；逐项结果操作调用 Android 剪贴板、浏览器、FileProvider 和系统分享面板。

`assets/dcloud_uniplugins.json` 注册插件；`scripts/android.mjs` 将编译的 App 资源和官方 `dcloud_properties.xml` 放入生成 assets，生成对应 AppID 的 `dcloud_control.xml`。Gradle 读取 SDK libs、AppKey 和本机签名目录；不将密钥或 SDK 二进制加入版本控制。

从 workspace 根执行 `pnpm package:android debug apk` 或 `pnpm package:android release apk`。完整配置、AVD/真机调试和 AAB 命令见 [项目 README](../../../README.md)。

**当前尚未用真实 DCloud 离线 SDK 编译本模块**。平台 library 和测试 APK 已编译并在两台设备运行；它们不证明本宿主依赖、清单合并、插件装载、相机或完整 App 可以运行。SDK 到位后首先验证 debug / release 安装、实时 WebView 桥、冷热启动系统入口和 AppKey；发布前还需核对站点 `assetlinks.json` 的包名与最终签名，不能只依靠 manifest 的 `autoVerify`。
