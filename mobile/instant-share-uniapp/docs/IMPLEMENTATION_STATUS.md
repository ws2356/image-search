<!--
Purpose: Separate verified implementation evidence from pending native and device work.
Author: GPT-6 (Codex)
Created: 2026-12-05
-->
# 实施记录

用户已于 2026-12-05 授权继续完成项目，iOS 暂不实施。按计划先完成 Android 功能与验收，再做 Vant 与视觉统一；按相对独立任务分别提交。

**当前结论：Android 完整 debug / release APK 已构建并校验签名，基础控件版本已通过完整 App 自动化。** Debug 记录 `app/build/app-tests/run-wBPnkl` 覆盖冷热启动、真实桥、系统 NSD、错误/正确 PIN、单图/多图、全部接收类型、部分失败与重试、系统 chooser 返回、信任删除及进行中取消；release 记录 `run-nScbKg` 覆盖配对、文本/图片/混合接收、逐项分享及相机入口。PC 通信使用模拟器宿主地址，无 ADB reverse；NSD 使用独立测试 APK 的系统广播，外部 LAN 多播、真实相机解码和站点关联仍需单独验证。功能阶段完成后继续 Vant 阶段。

## 环境核查

- 本机有 HBuilderX 5.34、Java 17、Android SDK 36 / 37、Build Tools 36.0.0、ADB、Emulator 和 AVD `Medium_Phone_API_37.0`。
- Android 真机 `SM_G9730`（Android 12，ADB `R28M324N4HM`）及模拟器 `Medium_Phone_API_37.0`（ADB `emulator-5554`）均已运行平台测试 APK；模拟器现已安装完整 SnapGet debug APK。
- iOS 工具链、代码、构建和测试均按用户要求暂缓。
- 用户已创建 DCloud 应用，AppID `__UNI__9EE898B`、Android 包名 `net.boldman.snapget` 已配置到 `apps/mobile/src/manifest.json`；诊断直接读取该文件，拒绝与环境变量中旧 AppID 冲突的配置。
- 用户提供的 Android 离线 AppKey 和 SDK 路径已写入被 Git 忽略、权限为 `600` 的 `.env.local`；`doctor` 不回显密钥。
- 已通过 `pnpm android:signing create` 生成本机专用 APK 签名库，别名 `snapget`；SHA1 为 `4C:39:7C:83:5B:46:FC:9A:3F:01:CA:E6:37:87:64:FA:8B:44:DF:73`，可填写到 DCloud 申请离线 AppKey。签名库、密码及导出证书位于被忽略的 `native/android/signing.local/`，应备份后持续复用；宿主 Gradle 已为 debug / release 配置同一签名，实际 APK 签名仍待构建验证。
- 离线 SDK 为用户提供的 `Android-SDK@5.38.82692_20261125`；全部四项 DCloud npm 直接依赖统一固定为 `3.0.0-alpha-5030820261124002`，构建报告 `5.38 (vue3)`。宿主使用官方 `simpleDemo/libs`，保留 SDK 自带 FileProvider 的路径声明，避免覆盖其内部文件能力。AppID / AppKey 不是 PC 业务传输 API 凭据。

## 任务与验证

| 独立任务 | 实现进度 | 验证 |
| --- | --- | --- |
| DCloud 标识与 Android 签名 | manifest 作为标识来源，debug / release 共用本机签名，APK 构建后校验指纹 | 配置与资源检查通过；缺 SDK，正式 APK 尚未生成 |
| workspace、离线 UI 与 uni-app 容器 | 原生请求、订阅、快照恢复、扫码与返回键已接入 | `pnpm typecheck`、61 项 Vitest、`pnpm build` 通过；真实 WebView 桥待完整宿主 |
| PC 链接、清单与结果 | 单项/多项统一列表，逐项重试/复制/分享/预览，保留成功项 | 纯逻辑及原生单项文本/HTML/链接、双文件接收通过；页面逐项操作待宿主 |
| 手机发送与信任状态机 | 首次 PIN、错误重试、免 PIN 复访、信任失效提示、显式重发、取消/完成 | 两台设备的原生控制器已与真实 PC 路由联调；完整 UI 待验收 |
| Android 信任密码协议 | X25519 / HKDF / AES-GCM / HMAC 与现有编码 | 11 项 JVM 测试通过，含 PC 向量及 RFC 7748 向量 |
| 证书、TLS 与持久身份 | UUID/OID、DER 签名、固定对端公钥、Keystore 与原子信任仓库 | 安全协议累计 21 项 JVM 通过；两台 Android 设备身份/信任持久化通过 |
| HTTP 配对与 HTTPS 传输 | 地址回退、取消、签名请求、流式图片上传、清单/逐项下载及部分文件清理 | 配对 7 项、传输 8 项 JVM 通过；全部 JVM 合计 36 项 |
| Android NSD 发现 | TXT、多地址、设备去重/离线、串行 resolve、多播锁释放 | 已编译；真实 mDNS 广播在两台设备均超时，PC 日志多播报错，未验收 |
| 系统分享与结果输出 | Content URI 暂存、十项限制/类型优先、FileProvider、剪贴板/chooser 代码 | 两台设备暂存/选择/清理通过；正式 App 冷热启动和 chooser UI 待验收 |
| Android 宿主与打包脚本 | DCloud Module 注册、离线 assets、SDK 配置、AVD 优先调试、签名 APK/AAB 入口 | 缺 SDK 时明确失败；完整宿主尚未编译，不能证明发行包可运行 |
| Android 功能验收 | 部分完成，剩余见下文 | 平台测试通过不等于正式 App 验收通过 |
| Vant 与视觉统一 | Android 功能验收后，未开始 | 完成 Android 安装包回归后再进入 iOS 阶段 |
| iOS 能力、扩展、构建与测试 | 按用户要求暂缓 | 本轮未修改 iOS 工程或执行 iOS 测试 |

## 资源工程验证

- 扫码模块及 Android 相机权限已声明；URL 解析留在 DOM 页面，nvue 只返回扫描字符串。桥请求不依赖 `crypto.randomUUID`，扫码有独立超时，页面销毁会拒绝未完成请求；61 项测试、类型检查和资源构建通过。
- `pnpm install` 已生成独立 workspace 锁文件；按 pnpm 11 的 `allowBuilds` 仅允许 esbuild 构建脚本，禁用不需要的 core-js 构建脚本。
- `pnpm build` 成功产出 `dist/ui`、内置 HTML / JS / CSS 和 `apps/mobile/dist/build/app`，包含 nvue 页面资源；这不代表 APK 已生成。
- 官方 WebView SDK 1.5.8 已内置，代码正文与上游下载内容的 SHA-256 一致，运行时无需 CDN。
- 类型检查覆盖 UI、Core 和测试；nvue 容器由 uni-app 资源编译检查，尚未经手机运行验证。
- `pnpm run doctor` 默认诊断 Android 离线打包环境，读取 manifest 中的 AppID / 包名，缺少离线 SDK / AppKey 时返回失败；`resources` 模式只检查 Node/pnpm，`android-cloud` 模式不要求本地离线 SDK / AppKey。当前所有模式都跳过 iOS，不再因缺完整 Xcode 阻塞 Android；需带 `run`，避免与 pnpm 11 自带的 `doctor` 命令冲突。配置检查不代替安装包与插件验证。
- 诊断调整已通过 Bash 语法检查，以及资源模式、离线缺项、云端配置、环境 AppID 一致/冲突、非法模式的分支检查；未执行 iOS 构建或测试。
- 注册 AppID 后的构建发现编译器默认加入 uni统计，已通过 manifest 根节点 `uniStatistics.enable: false` 显式关闭；重新执行 `pnpm build` 通过，产物 manifest 中 AppID、`plus.distribute.google.packagename` 与关闭统计配置正确，`app-service.js` 不再包含 uni统计日志标记和统计采集域名。尚未以此证明原生 SDK 完全没有联网行为。
- Vitest 配置在 Vite 最终配置阶段连接一个不监听端口的 HTTP server，避免 Vite 5.2 在纯测试中尝试监听热更新端口；61 项测试在沙箱内通过，无端口权限错误。新增桥事件解绑、快照版本顺序、并发取消、入口拒绝时保留队列及结果 HTML/外链限制测试。

## 原生协议验证

- `pnpm test:native` 编译 Java 8 基线的 Android 可复用模块；使用 Bouncy Castle 1.80 处理 X25519 / HKDF，JCA 处理 AES-GCM / HMAC，依赖记录 SHA-256 校验。
- 测试直接调用未改动的 PC `X25519TrustSessionKeyResolver`、`compute_pairing_auth` 和 `AesGcmTrustSessionProtector`，验证 Java 公钥、共享密钥、派生密钥、配对认证和加密信封字节一致；拒绝非法公钥和篡改标签。
- PC 已验证 Java 生成证书的 UUID 扩展及 DER ECDSA-SHA256 会话签名；修改会话 ID 后拒绝。测试只替换证书存储读取边界，保留现有 PC 的证书解析和签名验证逻辑。
- 本地真实 TLS 服务使用 PC 生成的自签证书；匹配公钥时 HTTPS 成功，错误公钥时失败。不发送 TLS 客户端证书，不修改全局证书校验设置。
- 原生 HTTP 配对集成测试启动未改动的 PC `InstantShareHTTPServer`，使用真实 FastAPI 路由和 `TrustSessionRegistry`；只隔离用户身份存储。首次 PIN、错误 PIN 后重试、扫码 opt、地址回退、设备 ID 绑定和关闭后拒绝请求均已通过。
- 原生客户端在等待无响应服务时，取消会实际中断网络请求；测试验证关闭和等待中的请求都在 3 秒内结束，不等 10 秒读取超时。
- `TransferClient` 与未改动的真实 PC HTTP/TLS 路由联调，覆盖 Unicode 文本、免 PIN 复访、同会话顺序多图、文本/HTML/链接领取、双文件下载、长度错误与显式重试、错误签名身份、取消后删除 `.part` 和上传前地址回退。传输不自动重试上传，避免重复交付。
- JVM 验证不依赖 DCloud AppKey。Android Keystore、Content URI 和原生控制器另外在设备上验证；完整宿主与 UI 的联调仍待 SDK。
- 资源编译命令报告 `5.27 (vue3)`，而本机 HBuilderX 安装版本为 5.34。离线 SDK 需按实际编译器版本匹配，尚未完成兼容验证。

## Android 设备验证（2026-12-05）

执行 `pnpm test:device DEVICE_SERIAL`，构建同一 `platform` 实现的 instrumentation APK。PC 端只隔离身份/信任存储和 OS 剪贴板，保留现有路由、协议、注册表、交付服务及 QR 领取语义；生产 PC 代码未修改。传输通过 ADB reverse，不代表真实 LAN 路由已通过。

| 设备 | 结果 | 本机证据目录（Git 忽略） |
| --- | --- | --- |
| Samsung SM_G9730 / Android 12 | 扩展普通模式通过，含错误/短 PIN、重入与迟到 PIN、单项文本/HTML/链接 | `native/android/platform/build/device-tests/run-XexKG7` |
| Medium_Phone_API_37.0 / API 37 | 扩展普通模式通过，含错误/短 PIN、重入与迟到 PIN、单项文本/HTML/链接 | `native/android/platform/build/device-tests/run-7f36Tw` |
| 同一模拟器，`--discovery` | 发现超时；前置收发通过 | `native/android/platform/build/device-tests/run-EaGivE` |
| 同一真机，`--discovery` | 发现超时；前置收发通过 | `native/android/platform/build/device-tests/run-EnSZpx` |

两台设备均验证不可导出的 Keystore 私钥、持久 UUID/证书、DER 签名、信任保存/重建/删除、FileProvider Content URI 字节保真、文本优先与十项限制、无支持内容错误、即时取消及迟到回调不恢复会话。完整 App 的相机、系统 chooser、WebView 界面和站点关联尚未测试。

mDNS 测试实际调用 PC `InstantShareMDNSAdvertiser`。PC 日志显示多播 socket `No route to host`；两台设备 30 秒内均未发现临时测试服务。该结果提示当前网络/多播环境存在障碍，但不足以断言 Android 发现实现已正确。需在可用局域网重新测试，不能以 ADB 转发替代发现验收。

## 当前阻塞与后续验收

1. **SDK 阻塞已解除**：用户已提供 5.38 SDK，debug / release APK 构建成功且签名 SHA1 与登记值一致；已重新通过类型检查、61 项 Vitest 与 5.38 资源构建。
2. **先验证宿主闭环**：执行 `pnpm package:android debug apk` 和 `pnpm debug:android --serial DEVICE`，核对 AppKey / 签名、插件加载、实时请求/事件、页面重建、返回键、后台/恢复以及相机拒绝/允许。
3. **恢复 LAN 发现与直连测试**：在允许多播的同一局域网重跑 `test:device --discovery`，再通过发现结果完成真实 LAN PIN 配对和双向传输，确认设备名称、端口与地址回退。
4. **完整 App 功能验收**：相册/浏览器冷启动与前台分享文本、链接、单图/多图；扫描实际 PC 二维码领取文本/HTML/链接/图片/普通文件/多项；检查单项仍在同一卡片列表，逐项复制/打开/预览/分享，错误/过期/取消、断网、部分成功和权限拒绝。
5. **发行验收**：构建 release APK，安装回归上述入口与收发；验证签名、临时授权及文件清理。核对 `dl.boldman.net/.well-known/assetlinks.json` 中的包名和最终签名，验证 HTTPS App Links；AAB 的最终签名/安装也需实际分发验证。
6. **再进入 Vant 阶段**：Android 功能验收通过后安装 Vant、建立主题与内置字体并回归关键链路。iOS 按本次要求继续暂缓。
