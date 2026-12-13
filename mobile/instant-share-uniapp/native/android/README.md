<!--
Purpose: Make native protocol, platform and complete-app validation independently reproducible.
Author: GPT-6 (Codex)
Created: 2026-12-05
-->
# Android 原生工程

最低 Android 26，compile / target SDK 36；Java 17+ 运行 Gradle，源代码以 Java 8 为基线。Gradle wrapper、依赖版本和 SHA-256 校验元数据纳入仓库。完整 App 需要匹配版本的 DCloud 离线 SDK，平台测试不需要。

| 模块 | 职责 |
| --- | --- |
| `security` | X25519 / HKDF-SHA256、AES-256-GCM、配对认证、Base64URL、P-256 证书与 DER 签名、TLS 公钥固定 |
| `protocol` | HTTP 功能查询与信任协商、签名 HTTPS 文本/图片/普通文件流式上传、清单领取和流式下载 |
| `platform` | Android Keystore 身份、原子信任存储、NSD、Content URI 暂存与会话控制 |
| `app` | DCloud 宿主、原生插件桥接、相册/文件选择器、显式剪贴板读取、系统分享/链接入口和逐项结果操作 |

原生身份私钥不导出。证书保留 PC UUID OID `2.25.37020860436019521`；HTTPS 只固定当前连接的已配对对端公钥，不替换全局校验设置，也不发送 TLS 客户端证书。X25519 / HKDF 和证书编码使用固定版本的 Bouncy Castle，AES / HMAC / 签名使用系统 JCA。

## JVM 与真实 PC 协议测试

在项目 workspace 根运行：

```bash
pnpm test:native
```

也可在本目录运行 `./gradlew :security:test :protocol:test`。首次执行需要下载固定的 Gradle / Maven 依赖。仓库根 `.venv/bin/python` 必须能够导入现有 PC 依赖；可用 `SNAPGET_PC_PYTHON` 指定其他已配置的 Python。

当前共 73 项测试：21 项安全协议、7 项配对客户端、11 项传输与真实查询联调、34 项功能查询客户端测试。真实 PC 模块生成固定输入向量并验证证书与签名；HTTP/TLS 测试启动真实 `InstantShareHTTPServer`、`InstantShareTLSServer`，使用真实注册表、路由、交付服务及 QR 领取逻辑，只替换用户身份/信任存储和系统剪贴板边界。普通文件测试覆盖首次协商、同批次、超额拒绝和免 PIN 空文件。

`FeatureQueryClient` 使用发现所得 HTTP 端口，支持重复功能参数、严格布尔结果、地址回退、3 秒连接/10 秒读取超时、1 MiB 响应上限及取消。404/405、`false` 和缺项返回结构化不支持结果；除 404/405 外的非 200、非严格 JSON、无效字段和网络错误返回查询异常。旧版 PC 的 POST 兜底路由可能让缺失的 GET 查询返回 405。`SessionController` 在读取信任或请求 PIN 之前检查整个文件批次，每次重试创建新查询；查询失败退出保留暂存内容，迟到结果由流身份与取消标记隔离。真实 PC 联调覆盖支持、显式不支持、模拟旧版 404/405 及升级后重新查询。

覆盖首次 PIN、错误 PIN 重试、扫码 opt、免 PIN 复访、Unicode 文本、同会话多图、文本/HTML/链接领取、批量文件、错误签名身份、错误 TLS 公钥、地址回退、取消及部分文件清理。测试文件保存在 `security/build`、`protocol/build` 或系统临时目录，不写入用户 PC 信任库。

## Android 平台测试

无需 DCloud SDK 即可构建 Android library 和专用 instrumentation APK：

```bash
./gradlew -PandroidPlatform=true :platform:assembleDebugAndroidTest
```

在 workspace 根选择已启动的模拟器或已连接真机：

```bash
pnpm test:device emulator-5554
pnpm test:device R28M324N4HM
pnpm test:device R28M324N4HM --discovery
```

测试脚本构建、安装测试 APK，启动隔离 PC 服务，通过 ADB reverse 转发随机端口，执行设备测试并保存日志；结束时只移除本次转发并停止本次 PC 服务。前置条件是 Java / Android SDK / ADB、已配置 PC Python，以及处于 `device` 状态的指定设备。脚本不会启动完整 SnapGet App。

普通模式覆盖不可导出 Keystore 私钥、身份重建、信任持久化/删除、Content URI 内容和清理、附件优先/十项限制/空输入、文本文件限长预览、立即取消和迟到回调，以及真实 PC PIN 重试、重入拒绝、免 PIN 复访、单项文本/HTML/链接和双文件接收。记录位于忽略的 `platform/build/device-tests/run-*`。

Android 13+ 使用系统照片选择器单选照片或视频。较旧系统使用限定图片和视频类型的文档选择器，普通文件使用 `ACTION_OPEN_DOCUMENT`。不申请整个相册或存储的读取权限；临时 URI 授权在选择器回调后立即用于后台暂存。相册、文件、剪贴板和外部 SEND 共用 `ShareStore`；最多 10 个附件，附件优先于附带文本。图片生成最长边约 512px 的 JPEG 缩略图，文本文件预览最多读取 8 KiB；实际发送始终读取原文件。普通文件批次需要支持 `/transfer/file` 的新版电脑端，图文原端点保持兼容。

`--discovery` 额外用真实 PC mDNS 实现广播临时测试服务，要求 Android NSD 在 30 秒内发现同名设备及正确端口。只有该项使用实际多播；普通模式的传输走 ADB 转发，不能证明 LAN 可达。2026-12-05 两台设备的普通模式通过；发现模式均超时，PC 日志有多播 `No route to host`，尚未通过 LAN 验收。

## 完整应用

配置、调试和 APK/AAB 入口见 [项目 README](../../README.md)。`-PandroidApp=true` 才加载 `app` 与 DCloud 依赖；默认 JVM 测试不会解析 Android 插件，`-PandroidPlatform=true` 只加载平台模块。

已接入 DCloud Android SDK `5.38.82692_20261125`，全部 DCloud npm 直接依赖统一到 `3.0.0-alpha-5030820261124002`，资源编译器为 5.38。完整 App 的系统分享入口、桥、PIN、双向传输与系统输出已在模拟器运行；平台层另有 Android 12 真机记录。

`pnpm test:app emulator-5554 [--release]` 验证已安装的完整 APK。Debug 操作真实 DOM，release 通过 Android 可访问性控件操作；系统 chooser 使用返回手势退出，避免重复 BACK 事件影响 App。测试 APK 中的 `AppFixtureActivity` 提供实际跨应用图片 URI 授权和 Android NSD 广播，未加入正式包。网络通过宿主地址，不使用 ADB reverse；这不代表外部 LAN 多播已验收。

所有实际证据、相机和发行验证边界见 [实施记录](../../docs/IMPLEMENTATION_STATUS.md)。
