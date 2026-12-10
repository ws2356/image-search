<!--
Purpose: Define the mobile port's scope against the existing desktop contract.
Author: GPT-5 (Codex)
Created: 2026-12-04
-->

# InstantShare / SnapGet 跨平台移动端需求

状态：2026-12-09 继续实施 iOS 原生接入、系统分享扩展和独立构建，目标为人工验收后替代旧 `mobile/instant-share` 工程。iOS 使用共享离线 Vue/Vant 页面与 WKWebView 宿主，Android 继续使用 uni-app/nvue。Android 进度见 [实施记录](./IMPLEMENTATION_STATUS.md)，iOS 见 [验收记录](./IOS_ACCEPTANCE.md)。

## 产品与范围

- 在本目录使用 uni-app 实现 Android、iOS App，以 pnpm 管理依赖；优先面向 Android 发布，前期尽量使用 Android 模拟器调试。先用基础控件和最少样式完成 Android 功能与 PC 兼容验收，再接入 Vant 组件库并统一视觉，之后实施 iOS 原生接入、构建与测试。
- 对外品牌沿用 SnapGet；InstantShare 是工程及协议名称。
- 手机与运行现有 SnapGet 的 PC 在局域网直接传输，无需账号或新增云端中转。
- 以当前 PC 服务端实际行为为兼容基准，以现有 iOS 功能为迁移参考，新版截图作为视觉参考。

## 功能清单

| 模块 | 必需行为 |
| --- | --- |
| 首次使用 | 展示 PC 安装和双向分享说明；提供扫码入口；首次成功会话后进入设备管理首页 |
| 手机发送入口 | “发送到电脑”卡片提供选择内容按钮，弹窗选择相册、文件 App 或粘贴剪贴板；系统分享的文本、链接、图片和普通文件自动填入同一卡片并选中，支持冷启动和运行中分享 |
| 发现 PC | 浏览局域网设备，展示搜索中、无设备、发现结果；选择目标并显示设备名称和地址 |
| 首次配对 | PC 显示 4 位 PIN，手机输入确认；支持输错重试与取消；成功后保存对端证书 |
| 再次发送 | 复用已建立的信任免输 PIN；信任失效时回到配对流程，避免盲目重传已成功的内容 |
| 手机 → PC | 文本及链接进入 PC 剪贴板；图片按 PC 配置保存或进入剪贴板；普通文件保存到 PC Downloads；每次仅选择并发送一项内容；已有内容时禁止添加，点击卡片右上角 × 删除后可重新选择 |
| 功能兼容性 | Mobile 在使用新增功能前查询目标 PC 的 HTTP Feature query 接口；普通文件发送首先检查 `mobile_to_pc.file_upload`。404/405 或不支持时提示更新电脑端并终止本次发送，保留待发送内容；其他 HTTP 状态、网络或响应错误单独提示并允许重试；纯图文不受影响 |
| 待发送预览 | 图片展示原生生成的缩略图；文本和链接按纯文本显示；常见文本文件提供限长预览；其他文件展示类型图标、文件名与大小；用户选择电脑后才发送 |
| PC → 手机入口 | 首页提供扫码接收，不提供手动粘贴分享链接的输入框和领取按钮；保留系统链接唤起的冷启动与运行中处理 |
| PC → 手机接收 | 领取分享、获取清单、下载单文件/多文件；无论一项或多项，都进入同一个卡片列表页面；显示总进度和各项等待、下载中、成功、失败状态 |
| 接收结果 | 文本、HTML、链接、图片和普通文件在统一卡片列表中按类型渲染；单项时列表仅含一张卡片，不打开单项专属全屏详情页；允许已完成项操作，部分失败不丢失已完成结果 |
| 结果操作 | 文本/HTML 可复制与逐项分享；链接可复制、打开及逐项分享；图片/文件可逐项调用系统分享 |
| 设置与信任管理 | 首页右上角齿轮进入独立设置页，展示已信任设备的名称、标识和删除本地信任操作，首页不展示信任设备卡片；页面返回按钮与 Android 返回键均回首页，保留待发送内容及选择；不虚构在线状态或配对时间 |
| 通用状态 | 连接中、传输中、成功、错误、重试、取消、完成退出；处理无网络、权限拒绝、失效二维码和对端退出 |
| 数据清理 | 身份和信任持久化；传输状态保留于会话；临时文件在分享完成、取消或安全过期后清理 |

## 必须保持的 PC 兼容契约

- mDNS 服务为 `_instantshare._tcp.local.`，读取 TXT 的 `ip`、`port`、`tls_port`、`device_name`、`ver`；支持多地址回退与去重。
- 使用 `/api/instant-share/v1` API 前缀：HTTP 进行 `trust/handshake`、`trust/apply`、`trust/confirm`；HTTPS 进行 `transfer/text`、`transfer/image`、`transfer/manifest`、`transfer/download/{index}`。这些传输接口使用 POST。
- 保持 X25519、HKDF-SHA256、AES-256-GCM 信封、Base64URL 和 `pairing_auth` 的现有编码与计算方式；PIN 和扫码 `opt` 分别作为配对短密钥。
- 持久化身份使用 P-256 证书与 `ecdsa-sha256` 会话签名，保留证书中的设备 UUID 扩展；不能误用其他路径中出现的 Ed25519 签名。
- 保持 `X-Session-Id`、`X-Correlation-Id`、`X-Session-Signature`、`X-Session-Signature-Alg`、`X-Peer-Device-Id`，以及图片的文件名、总数等请求头。
- HTTPS 校验配对所得对端公钥；使用应用层签名认证，不新增 TLS 客户端证书要求，不通过关闭证书校验实现连接。
- 识别现有 `https://dl.boldman.net/share` 链接中的 `ips`、`p`、`sp`、`sid`、`opt`、`did`；HTTP 与 TLS 端口不能混用。
- 遵守 PC 的领取、过期、取消、清单、文件索引和错误语义；原有文本/图片端点与二维码格式保持兼容。普通文件上传使用本轮新增的 `/transfer/file`、`payload_class=file`、`target_intent=clipboard_or_file` 与 `X-File-Count`，需要同步更新电脑端。
- 新增可扩展的 HTTP `GET /api/instant-share/v1/features`，通过重复的 `feature` 参数查询功能，HTTP 200 返回 `features` 布尔映射；未知功能返回 `false`。Mobile 仅在所需功能明确为 `true` 时进入配对与上传；404/405、`false` 或映射缺项提示更新 PC，其他错误不得误报为版本不兼容。每次发送重新查询，既有信任不能跳过；详细契约、分层与验收见 [实施方案 §4.1](./IMPLEMENTATION_PLAN.md#41-feature-query-与兼容性提醒2026-12-06)。

## 视觉与工程要求

- 功能阶段采用基础控件、系统字体和最少共享样式，只保障可读、可操作、基本布局及安全区；完整实现状态展示、统一接收列表和逐项操作，暂不接入 Vant、不还原截图或建设完整主题体系。
- Android 功能验收后接入 Vant，参考 `ui-design/instant-share/screenshots/new` 的浅色背景、蓝色主操作、卡片、设备选择、PIN 和结果页布局；不复刻截图中的手机外框。
- Vant 阶段集中建立设计 token：颜色、字号、字体、间距、圆角、阴影、安全区和 Vant 变量映射；页面禁止散落品牌色等设计常量。UI 替换后回归已经验收的关键功能。
- UI 与会话状态机、协议、原生能力、持久化分层；不把加密、网络或文件业务写进页面。
- 在 `scripts/` 提供环境诊断、开发、Android 模拟器启动与调试、资源构建及 APK/AAB 打包入口；兼容 ADB 真机，并在 README 说明前置条件。iOS 调试、打包和测试入口在 Vant 之后的 iOS 阶段补齐；缺少 iOS 工具链不阻塞 Android。
- 依赖版本与锁文件纳入版本控制；签名材料、密码和机器路径通过本地配置提供。
- 调试优先使用模拟器和现有工具；操作界面遇到障碍时，优先寻找并验证开源 CLI、MCP 或 skill，以操作模拟器和 SnapGet PC 弹窗；仍无法完成的部分提供明确步骤交由人工测试。
- 区分模拟器已验证、真机已验证和待人工测试的项目；局域网发现、真实相机扫码等能力按实际测试记录，不用注入链接或测试地址代替完整链路验收。

## 已确认的边界

- Android 每次仅保留一项待发送内容，包括文本、链接、图片、文档或视频等普通文件；相册和文件选择器均为单选。已有内容时禁止追加，删除后可重新选择。外部多个附件分享明确拒绝；单个附件优先于随附文本，未发送文本明确提示。图片沿用图片端点，视频及普通文件使用文件端点。
- iOS 复用共享身份、密码协议、mDNS 和系统附件提取；与 Android 的单项发送限制、文件兼容性查询和统一接收列表保持一致。签名与 App/Extension 标识沿用旧 iOS 工程。
- PC → 手机支持普通文件；接收 UI 始终为卡片列表，包括单项结果；保存到相册或文件目录通过系统分享面板逐项完成，不提供“全部分享”。
- PIN 实际为 4 位：`trust_server.py` 中存在“6 位”的过时注释，以 `_generate_pin_code()` 的实现为准。
- 不将浏览器端 WebRTC 作为原生 App 的默认传输方案；现有原生路径是 HTTP 信任协商及 HTTPS 传输。
- 不扩展账号、云端传输、跨网穿透、备份、聊天、历史记录或设备改名等功能。

## 核对来源

- PC：`instant_sharing/{contracts,mdns,https_bootstrap,https_tls_server,trust_server,security,trust_crypto,qr_trigger_handler}.py`。
- iOS：`mobile/instant-share/{App,ShareExtension}` 与 `mobile/ios-packages/InstantShareKit/Sources/{ISFromMobile,ISFromPC,ISDeviceManagement}`。
- 身份及 TLS：`mobile/ios-packages/Common/Sources/Common/Services/{KeychainAppIdentityProvider,TlsTrustDelegate}.swift`。
- 设计：新版截图及 `docs/superpowers/specs/2026-07-10-ios-file-card-receive-design.md`。
