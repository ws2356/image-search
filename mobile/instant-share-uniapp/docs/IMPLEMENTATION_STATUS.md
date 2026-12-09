<!--
Purpose: Keep delivered Android capabilities, reproducible evidence and remaining release checks accurate.
Author: GPT-6 (Codex)
Created: 2026-12-05
-->
# 实施记录

截至 2026-12-05，Android 功能、完整离线宿主及 Vant 视觉统一已实现，并已补齐“发送到电脑”卡片内的相册、文件 App、剪贴板入口与预览。已构建同签名的 debug APK、release APK 和 release AAB；安装包使用用户提供的 DCloud Android SDK 5.38。iOS 按本轮要求暂缓，未修改现有 iOS 工程，也未执行 iOS 构建或测试。

2026-12-06 页面调整：移除手动粘贴分享链接的输入框与领取按钮，保留扫码和系统链接唤起；首页右上角新增齿轮，信任设备管理移入独立设置页。设置页按钮及 Android 返回键均回首页，保留待发送内容和选择。已重新构建同签名的 debug / release APK 和 release AAB，新增验证见下文；随后新增的 Feature query 实现记录见下文专节。

2026-12-06 连续系统分享修复：从相册等应用再次分享有效内容时，原生控制器结束上一轮终态会话、清理旧发送项，并发布待发送快照；页面自动选中新内容，用户选择电脑后即可发送。普通唤起和输入读取失败保留旧结果；活跃连接、配对或传输保留，新内容由独立输入队列暂存。页面随会话切换清空 PIN 和预览，新内容清除上一轮操作错误。本次重新构建 debug / release APK，AAB 未重新构建。

**实现完成不等于所有发布环境均已验收。** 外部 PC 的局域网多播发现尚未通过当前环境测试；站点 App Links 关联文件尚未部署成功；物理相机与商店实际分发仍需针对性复核。操作步骤见 [发布前验收](./ANDROID_ACCEPTANCE.md)。

## 环境与安装包

| 项目 | 实际配置或产物 |
| --- | --- |
| DCloud AppID / Android 包名 | `__UNI__9EE898B` / `net.boldman.snapget`，来源为 `apps/mobile/src/manifest.json` |
| Android 版本 | 最低 API 26，compile / target API 36，版本 `0.1.0` / code `1` |
| DCloud 编译器 | 四项 npm 依赖固定 `3.0.0-alpha-5030820261124002`，实际报告 `5.38 (vue3)` |
| 离线 SDK | 用户提供的 `Android-SDK@5.38.82692_20261125`，使用官方 `simpleDemo/libs` |
| 工具链 | Java 17、Android SDK 36 / 37、Build Tools 36.0.0、ADB 和 Emulator |
| Debug APK | `native/android/app/build/outputs/apk/debug/app-debug.apk` |
| Release APK | `native/android/app/build/outputs/apk/release/app-release.apk` |
| Release AAB | `native/android/app/build/outputs/bundle/release/app-release.aab` |
| 测试设备 | Samsung SM_G9730 / Android 12；Medium_Phone_API_37.0 / API 37 |

本机 SDK 路径、离线 AppKey 位于忽略且权限为 `600` 的 `.env.local`。签名库与密码位于忽略的 `native/android/signing.local/`；须备份并持续复用。两种 APK 和 AAB 均校验为同一项目签名：

```text
SHA1   4C:39:7C:83:5B:46:FC:9A:3F:01:CA:E6:37:87:64:FA:8B:44:DF:73
SHA256 F2:B1:37:B5:02:45:3C:03:B3:42:10:D6:B4:0E:7F:3C:EE:66:DF:BE:69:03:4E:E1:E0:0E:D8:29:E0:AF:34:4D
```

`doctor` 检查本地离线、资源或云打包前置条件，不回显 AppKey；所有模式跳过 iOS。`uniStatistics.enable: false` 已关闭本项目不需要的 uni统计；不据此承诺整个第三方原生 SDK 无网络行为。

## 已交付能力

| 模块 | 实现与验证 |
| --- | --- |
| 离线容器和桥 | nvue 实时 WebView 通道、请求/响应、事件、订阅解绑、版本化快照、页面恢复、返回键与后台发现停止；完整 App 已运行 |
| PC 兼容协议 | X25519、HKDF、AES-GCM、HMAC、Base64URL、UUID/OID 证书、DER 会话签名、固定对端公钥的 TLS；真实 PC 向量及路由测试通过 |
| Android 平台 | 不可导出 Keystore 私钥、原子信任存储、Content URI 安全暂存、FileProvider、附件优先和十项限制；新增输入在 API 37 模拟器通过，原有平台能力另有 Android 12 真机记录 |
| 发现 | 系统 NSD、TXT 解析、多地址、去重与 resolve、离线更新和多播锁清理；完整 App 已发现独立测试 APK 的真实系统 NSD 广播；外部 PC 多播仍待验收 |
| 手机发送 | 卡片内选择相册照片、文件 App 文件或粘贴剪贴板；系统 SEND / SEND_MULTIPLE 冷热启动自动填入并选中；首次 PIN、错误重试、免 PIN 文本/图片/普通文件、顺序批量发送、显式重发、信任删除与失效状态 |
| 功能兼容性 | 普通文件及混合批次发送前查询目标 PC；404/405、明确不支持或缺少功能时提示更新，其他 HTTP 状态、连接及响应错误单独提示；保留内容和选择，可换电脑或重试；纯图文保持旧 PC 兼容 |
| 发送预览 | 图片用独立缩略图，文本/链接直接展示，UTF-8 文本文件最多预览 8 KiB，其他文件显示类型图标；取消系统选择保留原内容，返回键先关闭来源弹窗 |
| 手机接收 | 相机扫描现有 PC 链接及 VIEW 冷热启动；首页已移除手动粘贴领取入口；文本、HTML、链接、图片、普通文件和混合清单统一卡片列表 |
| 设置与信任管理 | 首页右上角齿轮进入设置，设备列表和删除本地信任集中在独立页面；页面返回与 Android 返回键回首页，保留待发送内容和设备选择 |
| 逐项操作 | 复制、系统打开链接、沙箱 HTML、图片 URI 预览及逐项系统分享；部分失败与重试保留已完成项，不提供批量分享 |
| 状态与清理 | 进度、错误、取消、迟到回调隔离、完成退出、暂存文件清理；上传结果不明时不自动重试 |
| 相机 | 权限预检、拒绝提示、再次允许、原生扫描预览和取消；虚拟相机实际识别 PC 二维码并完成领取 |
| Vant 与主题 | Vant 4.10.2、共享设计 token、蓝色主操作与浅色卡片、PIN、Dialog、Toast、Progress；离线 DM Sans / JetBrains Mono、中文系统回退与随包许可证 |
| 构建与签名 | 匹配 5.38 SDK 的离线宿主、调试/打包脚本、APK/AAB 签名检查及 App Links 文件生成；不自动发布商店 |
| iOS | 本轮暂缓 |

扫码和重新发现的按钮在真实设备测试中发现过未绑定控制器方法的问题，现已改为显式调用。相机权限拒绝后原 DCloud 扫码页会停留黑屏，现由容器先申请权限，拒绝时直接返回明确提示。两项修复均纳入安装包回归。

普通文件发送需要同时更新本仓库 PC 端：新增 `payload_class=file` 与签名流式 `/transfer/file`，始终原子保存至 Downloads，不受图片剪贴板偏好影响；保留中文文件名，避免覆盖同名文件。既有文本、图片、配对与电脑分享领取协议继续兼容。混合附件整体作为文件批次发送，图片仍可预览；附件伴随的说明文字不另行发送，界面显示忽略数量。

## Feature query 与兼容性提醒

2026-12-06 实现 Android 与 PC 功能查询，详细契约见 [实施方案 §4.1](./IMPLEMENTATION_PLAN.md#41-feature-query-与兼容性提醒2026-12-06)。iOS 仍暂缓。

- PC：`GET /api/instant-share/v1/features` 使用可重复的 `feature` 参数，统一功能表首项为 `mobile_to_pc.file_upload`；未知功能返回 `false`，空查询返回空表，响应禁止缓存。仅在信任、会话、交付依赖与 TLS 服务可用时声明支持。查询无需认证，不创建配对或传输会话，不触发 PIN 或上传。
- Android：卡片文件和系统普通文件/混合分享在配对、PIN 或上传前统一查询，已信任设备也不跳过；404/405、布尔 `false` 或缺少所需功能提示更新电脑端，目标电脑名称随提示展示。除 404/405 外的非 200 状态、网络/超时、无效 JSON 或非布尔字段以 `PC_FEATURE_QUERY_FAILED` 单独提示连接问题，不误报升级。405 兼容旧版 PC 仅支持 POST 的兜底路由。
- 交互与生命周期：显示“正在确认电脑功能”；失败后可直接重试或返回选择电脑，保留内容、预览及选择。查询阶段取消也保留内容；关闭网络连接并隔离迟到结果。每次发送、重试和换电脑都重新查询，无跨发送缓存。纯文本、链接和纯图片不查询，继续兼容旧 PC。
- 验证范围：真实 PC 路由联调覆盖支持、不支持、旧版 404/405 与升级后重试；完整 App 覆盖卡片入口、未配对/已信任、混合批次整体阻断、内容保留、换电脑及取消。换电脑使用同一隔离 PC 进程的两个系统 NSD 发现身份，不能替代两台物理电脑的 LAN 验收；外部 PC 与真机步骤见 [发布前验收](./ANDROID_ACCEPTANCE.md)。
- 安装产物：本轮重新构建 debug APK、release APK 与 release AAB，均校验为原项目签名。新版 AAB 已构建及验签，本轮未重复生成或安装 AAB 分包；完整 App 回归使用实际安装的 APK，未更新实体手机。

## 自动化证据

证据目录均位于本机被 Git 忽略的 `build/`，不提交用户文件、PC 临时身份、密钥或安装包。

### 类型、状态机与原生协议

- `pnpm typecheck`、70 项 Vitest 和完整 UI / nvue 资源构建通过。覆盖链接和清单映射、会话状态、桥事件解绑与快照顺序、并发取消、入口排队、HTML/外链限制，以及新增内容自动选中、保持手动选择、取消选择和文件图标映射。
- 2026-12-06 页面调整后，类型检查、70 项 Vitest 和完整资源构建再次通过；浏览器在 360px 宽度验证设置导航、设备列表与删除后的空状态、返回时保留内容和设备选择，以及无横向溢出。浏览器验证的原生边界使用测试快照，不替代下列安装包检查。
- `pnpm test:native` 的 37 项 JVM 测试通过：安全协议 21 项、配对 7 项、传输 9 项。
- 2026-12-06 Feature query：类型检查与 77 项 Vitest 通过；`pnpm test:native` 共 73 项 JVM 测试通过（安全协议 21、配对 7、真实 PC 传输/功能联调 11、功能查询客户端 34）。新增严格布尔与 JSON 校验、404/缺字段、错误状态、网络/超时、地址回退、无缓存、取消及迟到成功等分支。
- 2026-12-06 旧版 405 兼容修正：Feature query 将 404/405 均视为所查询功能不支持，其他非 200 仍为查询错误。类型检查与 77 项 Vitest 通过；75 项 JVM 测试通过（安全协议 21、配对 7、真实 PC 传输/功能联调 11、功能查询客户端 36），覆盖 404/405 无需有效 JSON、多项功能均不支持、升级后重新查询，以及 405 查询不触发配对或上传。debug APK、release APK 和 release AAB 已重新构建并验签。
- 本轮 PC 定向回归 `test_instant_share_{features,upload_endpoints,delivery,tls_server,lifecycle_notifications,runtime}.py` 共 41 项测试及 5 个 subtest 通过；验证功能表、完整服务依赖与 TLS 停止、查询无配对/上传副作用，以及既有传输和运行时生命周期。运行时测试需解除沙箱以使用 macOS 原生网络监控。
- PC 端测试复用实际 `InstantShareHTTPServer`、`InstantShareTLSServer`、注册表、QR 领取及交付服务；仅隔离身份/信任存储与系统剪贴板等外部边界。普通文件接口与文件交付扩展也由真实内部模块组合验证。
- 原生测试覆盖首次/错误 PIN、扫码 opt、免 PIN、Unicode 文本、多图、普通文件批次、中文文件名、空文件、超量拒绝、各类清单及双文件下载、错误签名/公钥、地址回退、取消中断和 `.part` 清理。验证字节兼容，而非只证明两端可以解密。
- PC 定向回归 `test_instant_share_{upload_endpoints,delivery,tls_server,mini_window,lifecycle_notifications}.py`：57 项及 12 个 subtest 通过，覆盖签名校验、文件批次、空文件、同名避让、路径拒绝及中断清理。另一次扩展检查中，旧 trust 测试仍有 3 个既存失败：期望六位 PIN（现为四位）、期望已迁移 HTTP 上传路径返回 503（现为 404），本轮未修改这些断言。
- 扩展运行 `test_instant_share_{security,signature_verification,session,receiver,sender_validation,qr_trigger}.py`：49 项通过、11 项失败。失败全部来自旧 QR 测试调用已移除的 `handle_claim`，或仍发送旧 `type=image`；这些测试与 QR 处理器本轮均未修改。真实 Unix socket 生命周期测试在解除沙箱限制后通过；实际签名 TLS 领取仍由 JVM 与完整 App 回归覆盖。

### Android 平台

| 设备与模式 | 结果 | `native/android/platform/build/device-tests/` 下记录 |
| --- | --- | --- |
| Samsung SM_G9730 / Android 12 | 平台完整普通模式通过 | `run-XexKG7` |
| Medium_Phone_API_37.0 / API 37 | 平台完整普通模式通过 | `run-7f36Tw` |
| Medium_Phone_API_37.0 / API 37（新增输入后） | 8 组平台检查通过，包括文档 URI、混合附件、文本预览、缩略图与原文件独立清理 | `run-3SDTz7` |
| Medium_Phone_API_37.0 / API 37（连续分享修复后） | 8 组平台检查通过；新增完成后不手动退出即可再次发送、普通唤起/无效分享保留结果、活跃连接与 PIN 配对期间新输入不覆盖会话 | `run-DtQLlN` |
| 真机外部 PC mDNS | 前置收发通过，发现超时 | `run-EnSZpx` |
| 模拟器外部 PC mDNS，启用 AndroidWifi 后复测 | 前置收发通过，发现仍超时 | `run-Vb4DAk` |

平台测试传输使用 ADB reverse，不能证明真实 LAN 可达；NSD 检查使用真实 PC 广播，没有用转发替代多播。PC 日志曾出现 `No route to host`，不足以判定 Android 实现无问题，需要可用 LAN 复核。

### 完整 App

`pnpm test:app emulator-5554` 操作实际 DOM、实时原生桥、系统 Intent、跨应用 URI 授权和 chooser；`--release` 使用系统可访问性控件及 ADB 截图，无需 WebView 调试。PC 连接使用模拟器宿主地址 `10.0.2.2`，不使用 ADB reverse；NSD 由独立测试 APK 通过 Android 系统服务广播，测试能力不进入正式 APK。

| 阶段 | 通过范围 | `native/android/app/build/app-tests/` 下记录 |
| --- | --- | --- |
| 基础控件 debug | 冷启动桥、PIN 错误/成功、免 PIN 单/多图、全部接收类型、部分失败与重试、chooser、信任删除、取消 | `run-wBPnkl` |
| 基础控件 release | 冷启动分享、PIN、文本/图片/混合接收、chooser、扫码入口 | `run-nScbKg` |
| Vant debug | 前述 15 项完整路径回归通过 | `run-9igwUl` |
| Vant debug（相机权限修复后） | 18 项通过：完整收发与结果、部分失败、取消，加相机拒绝、再次允许预览、返回取消 | `run-dDiIng` |
| Vant release APK | 8 项通过：系统分享、PIN、文本/图片/混合接收、chooser、相机拒绝/预览/取消 | `run-CqRYM5` |
| Vant release AAB 分包 | bundletool 1.18.3 校验并按设备生成，安装 base、arm64、语言和密度分包；与 release APK 相同的 8 项回归通过 | `run-SVgf9h` |
| Vant 虚拟相机 | 原生相机识别真实 PC 二维码，完成签名 TLS 文本领取，页面显示 `PC → Android 中文` | `virtual-camera/received.png`、`received.json` |
| 最终产物核对 | 文件图标修正后重建 debug / release APK 与 AAB；最终 release APK 和重新生成安装的 AAB 分包均实际领取混合清单并复核截图 | `final-release-smoke/apk/`、`final-release-smoke/aab/` |
| 内容选择 debug | 32 项通过：原有完整回归，加外部 PDF 自动填入/发送、来源弹窗与返回键、空剪贴板、文本/链接/图片粘贴、文件和照片系统选择/取消/预览/发送 | `run-Qf7hC7` |
| 内容选择 release APK | 实际安装新 release APK，关闭 WebView 调试；22 项通过，覆盖三种来源、预览、取消、普通文件和相册原始字节交付，以及接收与相机回归 | `run-CZ72qH` |
| 内容选择 release AAB 分包 | 新 AAB 经 bundletool 1.18.3 校验并生成设备分包，实际安装 base、arm64、en 和 xxhdpi；同一套 22 项发行回归全部通过 | `run-24ivWp` |
| 设置页 debug（2026-12-06） | 33 项通过：齿轮进入设置、首页隐藏信任卡片与手动领取输入、系统返回首页并保留内容选择、删除信任，以及完整内容选择、配对、收发、部分失败、取消和相机回归 | `run-zN865e` |
| 设置页 release APK（2026-12-06） | 23 项通过：实际可访问性控件点击齿轮、系统返回首页、首次 PIN、相册/文件/剪贴板选择及原始字节交付、文本/图片/混合接收和相机回归；新版 release AAB 已构建并校验签名，本次未重复执行 AAB 分包安装 | `run-2jJ53d` |
| 连续分享 debug（2026-12-06） | 33 项通过；文本完成页直接接收单图，单图完成页直接接收多图，均自动选中新内容、清理旧发送项，实际发送字节一致；其余完整回归通过 | `run-lpP5rR` |
| 连续分享 release APK（2026-12-06） | 24 项通过；完成页直接接收新的系统分享，选择电脑后一键发送并验证电脑收到新文本；文件/相册/剪贴板、接收与相机回归通过。已在模拟器安装签名 release APK，未更新实体手机 | `run-VZwlhD` |
| Feature query debug（2026-12-06） | 44 项通过；卡片及外部文件、未配对/已信任、旧版 404/明确不支持/查询异常、混合批次阻断、内容与选择保留、升级重试、换电脑、取消后迟到响应，以及旧 PC 图文和完整既有回归 | `run-qb4lp0` |
| Feature query release APK（2026-12-06） | 35 项通过；实际安装最终签名 APK，关闭 WebView 调试，通过系统控件验证同组兼容性、换电脑、可控查询取消、旧 PC 图文及卡片输入、接收、相机权限/预览/取消；未更新实体手机 | `run-PCKRMG` |
| Feature query 405 修正 debug（2026-12-06） | 未完成：两次冷启动均在连接离线 WebView 时超时，尚未进入功能查询场景；405 已由客户端单测和真实 PC 协议联调验证，本轮未重跑发行包完整 App 回归或 AAB 分包安装 | `run-Podfth`、`run-SoTx9F` |

虚拟相机测试将实际 PC 协议服务返回的会话参数按现有链接格式编码为 QR，加载到 Emulator 的 `virtualscene-image wall`，调整虚拟相机物理位置后由 DCloud 原生扫描器实际解码。没有使用链接 Intent 代替解码；该项证明扫描到领取的完整链路，不代替物理镜头、对焦与真实显示屏条件验收。

实际 WebView 中两种离线字体均通过 `document.fonts.load` 返回对应的 `loaded` 字体。回归曾发现驱动在异步发现尚未返回时点击禁用的发送按钮，已改为等待可用状态；release 驱动也对 Vant 图标字形和空白作定位归一化，没有修改业务状态绕过检查。最后核对截图时将不存在的 `file-o` 替换为有效的 `description-o`，随后重建全部安装产物。

本轮发行驱动额外核对安装包不带 `DEBUGGABLE`，等待搜索占位收起后再定位发送按钮；截图写入设备测试临时目录，避免进入系统相册。系统照片选择器可能返回数字文件名，因此相册断言核对缩略图/图片项及交付的原始字节，不依赖展示名。

功能查询的取消测试由隔离 PC 夹具先发送 JSON 空白并保持响应，取消确认后再释放结果；避免固定五秒延迟先于发行包的系统控件点击结束，误把已完成的发送当作取消场景。产品网络超时保持原配置，取消与迟到结果隔离仍由实际原生控制器执行。

## 发布前剩余检查

1. **外部 PC LAN**：同一允许多播的网络，发现实际 PC 后执行首次 PIN、免 PIN、双向传输及掉线恢复。现有系统 NSD 测试通过不能替代此项。
2. **物理相机与目标真机完整 App**：平台层已在 Android 12 真机通过，完整宿主主要在模拟器验收；用最终 release 包复核真实镜头和相册/文件应用授权。
3. **HTTPS App Links**：已生成 `dist/website/.well-known/assetlinks.json`。2026-12-05 站点实测 `dl.boldman.net` 返回 301，跳到 `aurora.boldman.net` 后 404；需要站点部署与设备关联验证。App 内扫码不依赖该关联。
4. **商店分发**：AAB 构建、签名和本地安装验证之外，商店审核、实际分发签名与 DCloud AppKey / App Links 的对应关系仍需发布账号操作；本轮未提交商店。

这些项目的前置条件、步骤和期望结果统一维护在 [发布前验收](./ANDROID_ACCEPTANCE.md)，不再将已解决的 SDK、宿主或 Vant 工作列为待办。
# 2026-12-09 iOS 后续实施

本文件保留 Android 阶段历史记录。iOS 暂缓的历史决策已由本轮要求更新：iOS 宿主与系统分享扩展位于 `native/ios`，复用现有离线 Vue/Vant 页面；构建签名和验证以 [iOS 说明](../native/ios/README.md) 与 [iOS 验收记录](./IOS_ACCEPTANCE.md) 为准。
