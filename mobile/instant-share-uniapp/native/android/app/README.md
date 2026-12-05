<!--
Purpose: Document the DCloud host boundary and the remaining installable-app acceptance work.
Author: GPT-6 (Codex)
Created: 2026-12-05
-->
# SnapGet Android 宿主

本模块打包 DCloud Android 离线运行时、uni-app 资源、本地 Vue UI 和项目原生能力。AppID、包名、版本从 `apps/mobile/src/manifest.json` 读取；debug / release 使用登记 AppKey 的同一签名身份。

`SnapGetEntry` 接收启动、`ACTION_SEND`、`ACTION_SEND_MULTIPLE` 和精确的 `https://dl.boldman.net/share` 链接，先在后台读取临时授权的输入，再启动 DCloud。`SnapGetModule` 通过 `SnapGet-Native` 的 request / subscribe / unsubscribe 接口适配平台控制器；逐项结果操作调用 Android 剪贴板、浏览器、FileProvider 和系统分享面板。

`selectContent` 提供 Android 13+ 系统照片选择器、兼容旧系统的文档选择器和用户主动触发的剪贴板读取。选择结果与外部分享统一交给平台层暂存，返回快照后在卡片中自动选中；取消选择保留原内容，原生模块销毁时结束未完成的选择回调。

`assets/dcloud_uniplugins.json` 注册插件；`scripts/android.mjs` 将编译的 App 资源和官方 `dcloud_properties.xml` 放入生成 assets，生成对应 AppID 的 `dcloud_control.xml`。Gradle 读取 SDK libs、AppKey 和本机签名目录；不将密钥或 SDK 二进制加入版本控制。

从 workspace 根执行 `pnpm package:android debug apk` 或 `pnpm package:android release apk`。完整配置、AVD/真机调试和 AAB 命令见 [项目 README](../../../README.md)。

已使用官方 Android SDK `5.38.82692_20261125` 构建 debug / release APK，两种 APK 的签名均与登记 AppKey 的项目身份一致。资源编译器同为 5.38。完整 debug App 已验证插件加载、实时双向桥、冷热启动入口、PIN 与双向传输；`pnpm test:app emulator-5554` 保存实际 App 证据。发行包使用 `--release` 模式通过 Android 可访问性操作，保持关闭 WebView 调试。实际结果见项目实施记录。

SDK 自带的 DCloud FileProvider 继续使用其原始路径配置；项目自己的分享文件使用独立 `${applicationId}.files` authority。站点 `assetlinks.json` 通过 `pnpm android:links` 生成，须部署并验证包名与最终签名，不能只依靠 manifest 的 `autoVerify`。
