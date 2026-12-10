<!--
Purpose: Record replacement-iOS build evidence and the remaining physical-device acceptance.
Author: GPT-5 (Codex)
Created: 2026-12-09
-->
# iOS 替换验收

本轮目标是由 `instant-share-uniapp` 同时提供 Android 和 iOS SnapGet。iOS 的工程、原生宿主和系统分享扩展都位于 `native/ios`，复用共用 Vue/Vant 页面；不依赖旧 `mobile/instant-share` 工程。旧工程保留至人工验收完成。

## 构建记录

2026-12-09，本机完整 Xcode 27.2 / iOS 27.2 SDK：

| 项目 | 状态 |
| --- | --- |
| 共享前端 `pnpm typecheck` | 通过 |
| 共享前端 `pnpm test` | 77 项通过 |
| Debug 模拟器 App + Extension 编译、启动与 Keychain 身份初始化 | 通过 |
| Debug 真机 App + Extension，已有开发签名和描述文件 | 通过 |
| 真机产物 `codesign --verify --deep --strict` | 通过 |
| Release App + Extension 发行签名归档 | 通过，最终代码已重新归档 |
| App Store Connect IPA 导出 | 通过，最终归档已重新导出 |
| 模拟器原生 XCTest / PC 协议 / 页面运行测试 | 15 项通过，0 失败、0 跳过 |

以上构建记录不代表已安装到手机、已上传商店或已经完成真机功能验收。Debug 真机包和 Release 归档均通过 `codesign --verify --deep --strict`；独立 `pnpm build:ios` 也已通过。

原生测试证据：`native/ios/build/tests/run-1796829305156/Results.xcresult`，同目录 `test.log` 保存实际桌面 HTTP/TLS 服务和 XCTest 日志。覆盖首次与错误 PIN、免 PIN 文本发送、普通文件兼容性阻断、混合图片/视频原始字节、取消后新会话、TLS 公钥不匹配、各类型统一接收、部分失败重试及内置页面的真实 WKWebView 桥接。

桌面协议会永久标记已经丢失的源文件；恢复同名文件后重试仍返回过期，测试确认已完成的其他项继续可用。此时应在电脑重新生成分享，而不是期待手机重新下载成功。

本机开发签名产物：`native/ios/build/device/derived-data/Build/Products/Debug-iphoneos/SnapGet.app`，包含 `PlugIns/ShareExtension.appex`。本次构建使用单独输出目录，常规 `pnpm debug:ios` 默认输出位置仍按 iOS README。

最终发行归档为 `native/ios/build/SnapGet.xcarchive`，IPA 为 `native/ios/build/ipa/SnapGet.ipa`（约 12 MB）。发行 IPA 用于 App Store Connect，真机人工测试请用 Xcode 运行开发签名 Debug 包。构建日志分别为 `build/final-device.log`、`build/final-simulator.log`、`build/final-archive.log` 和 `build/final-export.log`，均相对于 `native/ios`。产物和测试证据留在本机忽略目录，不提交二进制包或证书。

## 2026-12-10 覆盖升级启动修复

真机人工测试发现覆盖安装后首页黑屏，切到后台时报 `SwiftUICore/Logging.swift:232: Fatal error: Missing AppGraph`。手机的系统场景恢复记录仍指向旧版 `SwiftUI.AppSceneDelegate` 和 `InstantShare.RootView`；新版纯 UIKit 应用入口不能提供该场景需要的 SwiftUI AppGraph。前一轮的单测在测试宿主内直接创建网页控制器，没有覆盖旧版场景恢复路径。

已在独立模拟器用最小 SwiftUI 旧版测试包保存场景，再覆盖安装 UIKit 版本，复现相同黑屏和异常。仅补 `configurationForConnecting` 无效。修复保留 SwiftUI `App` / `WindowGroup` 应用生命周期，并通过 `UIViewControllerRepresentable` 承载现有网页控制器，继续处理 Universal Links 与发现服务的前后台生命周期；没有删除 App 数据或恢复记录。

保留旧场景后的自动化回归：`pnpm test:ios --upgrade 2DFC098E-D657-4DB6-A9E5-1CF60F9428D3`，共 16 项通过、0 失败、0 跳过。新增 XCUITest 验证真实应用首页、连续两次前后台切换及终止后冷启动；原有 15 项原生/PC 协议/页面测试继续通过。证据为 `native/ios/build/tests/run-1796833247294/Results.xcresult`，同目录保留 `legacy-scene.data` 和 `test.log`。

修复后的真机 Debug App + Share Extension 构建通过，`codesign --verify --deep --strict` 通过；产物为 `native/ios/build/device/derived-data/Build/Products/Debug-iphoneos/SnapGet.app`，日志为 `native/ios/build/scene-fix-device.log`。尚待用户在原 iPhone 上直接覆盖安装，人工确认本次启动修复。

Release 发行签名归档和 App Store Connect IPA 已用本次修复重新生成，归档的 App + Extension 深度签名校验通过。产物仍为 `native/ios/build/SnapGet.xcarchive` 和 `native/ios/build/ipa/SnapGet.ipa`（约 11 MB），日志为 `native/ios/build/scene-fix-archive.log` 和 `native/ios/build/scene-fix-export.log`；未上传 App Store Connect。

## 2026-12-10 图片、视频和文件发送修复

真机系统分享入口可展示附件，但点击发送时报 `NATIVE_ERROR: 未能读取数据，因为数据丢失。`。网页将 Vue 响应式电脑对象直接交给 WebKit，原生收到的请求中整个 `params.device` 字段被丢弃；解析电脑地址因此失败，尚未开始读取上传文件。修复前的真实 WKWebView 诊断记录见 `native/ios/build/tests/run-1796915916572/test.log`，可对照网页完整请求与原生仅剩 `payloadId` 的参数。

共用宿主现在先按 JSON 契约序列化并还原请求，再调用 WebKit 消息入口，确保 App 和 Share Extension 都收到普通对象。新增页面集成回归在真实 Vue 页面点击电脑选项和发送按钮，通过实际桌面 HTTP/TLS 服务完成图片、21 MiB 视频类型附件和普通文件发送，逐一核对桌面副本的 SHA-256；覆盖首次 PIN 配对和后续免 PIN 发送。视频类型附件使用合成字节验证流式上传，不替代真实相册视频和文件提供方的人工测试。

`pnpm test:ios 2DFC098E-D657-4DB6-A9E5-1CF60F9428D3`：17 项通过、0 失败、0 跳过，包含原有协议及生命周期回归。最终测试证据：`native/ios/build/tests/run-1796916291992/Results.xcresult`，同目录 `test.log`。

修复后的 Debug 真机 App 和 Share Extension 已使用既有开发签名构建通过，两者 `codesign --verify --deep --strict` 校验通过。产物为 `native/ios/build/device/derived-data/Build/Products/Debug-iphoneos/SnapGet.app`，构建日志为 `native/ios/build/media-fix-device.log`。本次更新开发签名产物，Release 归档和 IPA 仍为上一轮场景修复版本；请通过 Xcode Debug 覆盖安装复测系统分享图片、原始视频和普通文件。

## 2026-12-11 单项发送与首页简化

移除首页右上角静态“局域网”标签。待发送区域只显示一项文本、链接、图片、视频或文件；选择后禁用“选择内容”，通过卡片右上角 × 删除后才可重新选择。相册和文件选择器均为单选，原生暂存入口拒绝追加第二项及多个外部附件，保留原内容；单个附件仍优先于附带说明文字。电脑发到手机的多项接收列表继续可用。

验证结果：`pnpm typecheck`、`pnpm build` 通过，`pnpm test` 共 79 项通过。`pnpm test:ios 2DFC098E-D657-4DB6-A9E5-1CF60F9428D3` 共 19 项通过、0 失败、0 跳过，证据为 `native/ios/build/tests/run-1796919380627/Results.xcresult`。回归覆盖原生拒绝第二项及多个附件、拒绝时清理临时文件、实际网页点击 × 后可重新选择，以及图片、21 MiB 视频类型附件和普通文件分别发送后的 SHA-256。

`pnpm debug:ios` 已构建开发签名 App + Share Extension，`codesign --verify --deep --strict` 通过。本轮产物为 `native/ios/build/derived-data/Build/Products/Debug-iphoneos/SnapGet.app`，日志为 `native/ios/build/single-content-device.log`；Release 归档及 IPA 未重新生成。Android 的原生单项限制及测试脚本同步更新，但本机缺少 Gradle 9.9.1，下载未完成，未进入 Android 原生编译；本轮不能据此声称 Android 构建或设备回归通过。

尚待用户用 iPhone 覆盖安装，逐一检查文本、图片、视频、普通文件的选择、删除、重新选择及发送；从其他 App 分享多个附件应提示每次只能分享一项。

## 人工测试

使用 Xcode 打开 `native/ios/SnapGet.xcodeproj`，先执行 `pnpm ios:prepare`，选择已注册 iPhone，运行 `SnapGet` scheme 的 Debug 配置。App 和 Extension 应显示相同版本与构建号。

1. **安装与升级**：保留旧 SnapGet，直接覆盖安装；首页应正常显示，不应黑屏。检查原有已信任电脑仍在设置中，首次发送无需重新输入 PIN。首次全新安装应展示使用说明。
2. **局域网发现**：允许局域网权限，同 Wi-Fi 搜索电脑；检查多地址、重搜、电脑离线和拒绝权限时的行为。IP 改变后仍应按设备身份复用信任。
3. **首次配对**：从首页选择文本/图片发送；输入错误四位 PIN，再输入正确 PIN；分别验证取消配对与电脑退出。
4. **手机发送**：选择照片、文件和剪贴板文本/链接/图片；确认原文件名和字节内容，每次只允许选择一项，选择电脑后才发送。选择后“选择内容”禁用；点卡片右上角 × 删除后可再次选择，取消选择不留下空卡片。
5. **系统分享**：从照片、文件、浏览器、聊天 App 分享文字、链接、图片、视频、普通文件；多张图片或图片与视频混合分享应明确提示每次只能分享一项，不产生待发送卡片。检查单个视频不会被预览图或附带文字替代；在 App 未运行和已运行时均验证。
6. **电脑兼容性**：向不支持普通文件的旧电脑发送文件，应提示更新且不上传；“重试”和“返回选择电脑”保留待发内容。纯图文仍可发送。
7. **扫码接收**：首次允许/拒绝相机权限、取消扫描、扫描无效二维码、扫描有效分享；验证文本、HTML、链接、图片、文件、单项及多项统一卡片。
8. **系统链接**：分别从 App 关闭及运行状态点击 `https://dl.boldman.net/share?...`，验证 Universal Link 路由。此项依赖网站 AASA 与既有 App ID 的关联配置。
9. **逐项操作**：复制文本/HTML、复制及打开链接、预览图片、系统分享图片/文件并保存到相册或文件 App。iPad 上分享面板应正确定位。
10. **异常与生命周期**：大文件中断网络、取消传输、部分接收失败并单项重试；已完成项仍可操作；已有待发送内容时，新系统分享应提示先删除原内容，保留原内容及传输状态；连续两次切后台/回前台、强制终止后冷启动及页面重建后检查状态。
11. **信任管理**：忘记电脑后再次发送应重新配对；电脑更换身份/证书时不能绕过 TLS 检查。
12. **扩展退出**：完成、取消、提取失败后关闭分享扩展，回到来源 App；再次分享能正常开始新会话。
