<!--
Purpose: Separate verified implementation evidence from pending native and device work.
Author: GPT-6 (Codex)
Created: 2026-12-05
-->
# 实施记录

用户已于 2026-12-05 授权开始实施；按相对独立任务分别提交。同日最新调整：Android 功能与验收 → Vant 与视觉统一 → iOS 原生接入、构建与测试。

## 环境核查

- 本机有 HBuilderX 5.34、Java 17、Android SDK 36 / 37、Build Tools 36.0.0、ADB、Emulator 和 AVD `Medium_Phone_API_37.0`。
- 当前插入的 Android 真机已由 ADB 识别为 `SM_G9730` 且状态为 `device`；尚无 APK 可供安装或运行。
- 当前只有 Xcode Command Line Tools，没有可用的完整 Xcode；iOS 工具链、构建和测试已排到 Vant 之后，不阻塞当前 Android 开发。
- 用户已创建 DCloud 应用，AppID `__UNI__9EE898B`、Android 包名 `net.boldman.snapget` 已配置到 `apps/mobile/src/manifest.json`；诊断直接读取该文件，拒绝与环境变量中旧 AppID 冲突的配置。
- 用户提供的 Android 离线 AppKey 已写入被 Git 忽略、权限为 `600` 的 `.env.local`；`doctor` 会在不回显密钥的前提下读取该配置。离线 SDK 尚未配置。
- 已通过 `pnpm android:signing create` 生成本机专用 APK 签名库，别名 `snapget`；SHA1 为 `4C:39:7C:83:5B:46:FC:9A:3F:01:CA:E6:37:87:64:FA:8B:44:DF:73`，可填写到 DCloud 申请离线 AppKey。签名库、密码及导出证书位于被忽略的 `native/android/signing.local/`，应备份后持续复用；尚未配置到原生 APK 构建。
- 尚未配置本项目 DCloud 离线 SDK；这是当前本地离线打包路线的缺项，不是资源构建或所有打包路线的共同前置条件。AppID / AppKey 用于 DCloud 工具链与 SDK 配置，不是 PC 业务传输 API 凭据。

## 任务与验证

| 独立任务 | 实现进度 | 验证 |
| --- | --- | --- |
| DCloud 标识与 Android 签名准备 | 已配置 AppID / 包名和本机离线 AppKey，已生成本机签名身份和指纹查询脚本 | 资源构建通过；指纹读回、密码不输出、拒绝覆盖、文件权限与 Git 忽略、离线配置读取和非法参数检查通过；待离线 SDK 及 Android 原生打包集成 |
| 最简 workspace、离线 UI 与 uni-app 容器 | 资源工程完成 | `pnpm typecheck`、40 项测试、`pnpm build` 通过；原生运行待验证 |
| PC 链接与接收清单契约 | 已实现纯 Core 解析及异常输入校验 | `pnpm typecheck`、40 项测试通过；真实 PC 链路待原生能力可用后验证 |
| 扫描 PC 分享二维码 | 已接入 uni-app 扫码桥及 SnapGet 分享链接识别 | `pnpm typecheck`、`pnpm build` 通过；相机实机操作待 App 原生基座验证 |
| 统一接收列表状态逻辑 | 已实现单项/多项共用模型、逐项重试、取消和进度汇总 | `pnpm typecheck`、40 项测试通过；真实下载仍待原生能力可用后验证 |
| 手机发送与信任状态机 | 待实施 | 待单元及真实 PC 模块兼容验证 |
| Android 信任密码协议 | 已实现 Java 模块、Gradle wrapper 和真实 PC 兼容测试入口 | 11 项 JVM 测试通过，含现有 PC 模块生成的向量和 RFC 7748 固定向量；App 装载待 SDK 验证 |
| 原生证书身份格式与 TLS 固定公钥 | 已实现 UUID 扩展、DER 会话签名、单连接 TLS 公钥校验 | 合计 21 项 JVM 测试通过；包含真实 PC 验签、真实本地 HTTPS 成功及错误公钥失败；Keystore 与 App 装载待验证 |
| 原生 HTTP 配对客户端 | 已实现真实握手、PIN 请求、PIN / opt 确认及错误码保留 | 合计 28 项 JVM 测试通过；含现有 PC HTTP 服务集成、真实网络等待取消；App UI 和局域网设备联调待 SDK |
| Android 原生能力与系统入口 | 待实施 | 待原生构建和模拟器联调 |
| Android 功能验收 | 待实施 | 不以浏览器预览代替 |
| Vant 与视觉统一 | Android 功能验收后，未开始 | 完成 Android 安装包回归后再进入 iOS 阶段 |
| iOS 能力、扩展、构建与测试 | Vant 之后，未开始 | 届时配置完整 Xcode 并验证主应用和扩展 |

## 资源工程验证

- 扫码模块及 Android 相机权限已声明；URL 解析留在 DOM 页面，nvue 只返回扫描字符串。桥请求不再依赖 `crypto.randomUUID`，扫码有独立超时，页面销毁会拒绝未完成请求；40 项测试、类型检查和资源构建通过。
- `pnpm install` 已生成独立 workspace 锁文件；按 pnpm 11 的 `allowBuilds` 仅允许 esbuild 构建脚本，禁用不需要的 core-js 构建脚本。
- `pnpm build` 成功产出 `dist/ui`、内置 HTML / JS / CSS 和 `apps/mobile/dist/build/app`，包含 nvue 页面资源；这不代表 APK 已生成。
- 官方 WebView SDK 1.5.8 已内置，代码正文与上游下载内容的 SHA-256 一致，运行时无需 CDN。
- 类型检查覆盖 UI、Core 和测试；nvue 容器由 uni-app 资源编译检查，尚未经手机运行验证。
- `pnpm run doctor` 默认诊断 Android 离线打包环境，读取 manifest 中的 AppID / 包名，缺少离线 SDK / AppKey 时返回失败；`resources` 模式只检查 Node/pnpm，`android-cloud` 模式不要求本地离线 SDK / AppKey。当前所有模式都跳过 iOS，不再因缺完整 Xcode 阻塞 Android；需带 `run`，避免与 pnpm 11 自带的 `doctor` 命令冲突。配置检查不代替安装包与插件验证。
- 诊断调整已通过 Bash 语法检查，以及资源模式、离线缺项、云端配置、环境 AppID 一致/冲突、非法模式的分支检查；未执行 iOS 构建或测试。
- 注册 AppID 后的构建发现编译器默认加入 uni统计，已通过 manifest 根节点 `uniStatistics.enable: false` 显式关闭；重新执行 `pnpm build` 通过，产物 manifest 中 AppID、`plus.distribute.google.packagename` 与关闭统计配置正确，`app-service.js` 不再包含 uni统计日志标记和统计采集域名。尚未以此证明原生 SDK 完全没有联网行为。
- Vitest 配置在 Vite 最终配置阶段连接一个不监听端口的 HTTP server，避免 Vite 5.2 在纯测试中尝试监听热更新端口；40 项测试在沙箱内通过，无端口权限错误。

## 原生协议验证

- `pnpm test:native` 编译 Java 8 基线的 Android 可复用模块；使用 Bouncy Castle 1.80 处理 X25519 / HKDF，JCA 处理 AES-GCM / HMAC，依赖记录 SHA-256 校验。
- 测试直接调用未改动的 PC `X25519TrustSessionKeyResolver`、`compute_pairing_auth` 和 `AesGcmTrustSessionProtector`，验证 Java 公钥、共享密钥、派生密钥、配对认证和加密信封字节一致；拒绝非法公钥和篡改标签。
- PC 已验证 Java 生成证书的 UUID 扩展及 DER ECDSA-SHA256 会话签名；修改会话 ID 后拒绝。测试只替换证书存储读取边界，保留现有 PC 的证书解析和签名验证逻辑。
- 本地真实 TLS 服务使用 PC 生成的自签证书；匹配公钥时 HTTPS 成功，错误公钥时失败。不发送 TLS 客户端证书，不修改全局证书校验设置。
- 原生 HTTP 配对集成测试启动未改动的 PC `InstantShareHTTPServer`，使用真实 FastAPI 路由和 `TrustSessionRegistry`；只隔离用户身份存储。首次 PIN、错误 PIN 后重试、扫码 opt、地址回退、设备 ID 绑定和关闭后拒绝请求均已通过。
- 原生客户端在等待无响应服务时，取消会实际中断网络请求；测试验证关闭和等待中的请求都在 3 秒内结束，不等 10 秒读取超时。
- 此测试不依赖 DCloud AppKey；它证明密码、身份格式和 TLS 公钥验证兼容，不证明已完成 Android Keystore 持久身份、完整业务网络传输、原生插件装载或真实手机验证。
- 资源编译命令报告 `5.27 (vue3)`，而本机 HBuilderX 安装版本为 5.34。离线 SDK 需按实际编译器版本匹配，尚未完成兼容验证。
