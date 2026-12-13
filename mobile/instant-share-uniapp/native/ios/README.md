<!--
Purpose: Make the replacement iOS host, signing and device acceptance reproducible.
Author: GPT-5 (Codex)
Created: 2026-12-09
-->
# SnapGet iOS

本目录是 `instant-share-uniapp` 的 iOS 原生宿主。App 和 Share Extension 加载与 Android 相同的 `apps/ui` Vue/Vant 离线页面，并实现 `packages/core` 的消息、快照和事件契约。iOS 通过 `WKWebView` 承载这些页面，不加载 DCloud 运行时，也不需要 iOS DCloud SDK / AppKey。Android 继续使用现有 uni-app/nvue 宿主。

项目可以直接打开 `SnapGet.xcodeproj`，选择 `SnapGet` scheme。构建前先从仓库的 `mobile/instant-share-uniapp` 目录执行：

```bash
pnpm install --frozen-lockfile
pnpm run doctor ios
pnpm ios:prepare
```

`WebUI/` 是生成资源，不提交；App 和 Extension 都包含页面、字体和开源许可证。原生代码只读取该 bundle 目录。网页只持有不透明文件句柄和限长预览，不接触私钥或可任意读取的文件路径。

## 架构

| 目录 | 职责 |
| --- | --- |
| `Platform/` | 会话状态、信任元数据、受控文件暂存、Feature query、固定对端公钥的签名流式传输 |
| `Host/` | 离线资源与消息桥、照片/文件选择、显式剪贴板读取、相机扫码、逐项复制/分享 |
| `App/` | SwiftUI 场景生命周期、持有 UIKit 网页宿主、冷启动和运行中 Universal Link 入口 |
| `ShareExtension/` | 在系统分享面板内提取原始附件、展示共用页面并完成发送 |
| `Configuration/` | 已注册开发团队、App 和 Extension 各自的手动签名配置 |
| `Tests/` | 清单/链接校验、文件生命周期、真实 PC 协议及 WKWebView 页面集成测试 |
| `UITests/` | 实际启动 App，验证首页加载、前后台切换和冷启动 |

复用 `mobile/ios-packages/Common` 的共享 Keychain 身份、P-256 设备证书和会话签名；配对密码协议、mDNS 和系统附件提取直接编译 `mobile/ios-packages/InstantShareKit/Sources/ISFromMobile/Services` 中的源文件。它们只有一份实现。新工程不引用旧 `mobile/instant-share` 工程、构建脚本或资源路径；废弃旧工程时仍须保留 `mobile/ios-packages`。

主 App 保留原版 SnapGet 的 SwiftUI `App` / `WindowGroup` 生命周期，通过 `UIViewControllerRepresentable` 承载现有 UIKit/WKWebView 页面。覆盖安装会保留系统记录的 `SwiftUI.AppSceneDelegate`；改用纯 UIKit 应用入口会让旧场景缺少 AppGraph，表现为启动黑屏、切后台崩溃。不要用删除用户恢复状态或要求卸载来规避升级问题。每个场景持有稳定的网页控制器，统一处理链接、恢复发现和后台停止发现。

会话控制器独立于网页生命周期，单个宿主一次只有一个活动会话。页面重建后读取有版本的快照。取消会关闭当前 URLSession，并阻止旧任务写回新的会话。App 和 Extension 是 iOS 管理的独立进程，各自拥有会话；Extension 在自身界面中直接传输，不依赖跳转主 App。

网页到原生的消息在 `window.uni.postMessage` 适配入口按 JSON 契约序列化并还原为普通对象，再交给 WebKit。Vue 响应式对象不能直接传入 `WKScriptMessageHandler`；嵌套的电脑信息可能被 WebKit 丢弃，使发送在建立会话前就因缺少参数失败。主 App 和 Extension 使用同一入口。

发送流程先检查普通文件所需的 `mobile_to_pc.file_upload`；只有严格布尔 `true` 才配对或上传。纯图片保留图片协议，视频、普通文件使用文件协议。每次只允许一项待发送内容，相册和文件选择器均为单选，多个外部附件会被明确拒绝；删除当前卡片后才能重新选择。单个附件优先于随附文字。图片预览只解码缩略图，文本文件只读取前 8 KiB。

从 App 内相册选中的 MOV 视频优先导出为 MP4。先尝试保留音视频编码直接换封装，需要时使用系统高质量导出。两种方式均失败时使用原始视频，已经是 MP4 的视频直接发送。

接收始终使用统一清单，包括单项内容；逐项调用下载端点以完成领取。内联文本与清单核对，文件通过 URLSession 下载到磁盘，不整文件载入内存。取消/部分失败保留已完成项，失败项可单独重试。

## 构建和签名

```bash
pnpm build:ios                  # 本地 ad-hoc 签名的模拟器 App 和 Extension，无需开发证书
pnpm debug:ios                  # 开发证书签名的真机 App 和 Extension
pnpm package:ios archive        # 发行证书签名的 Release xcarchive
pnpm package:ios export         # 从该 archive 导出 App Store Connect IPA
```

默认使用 `/Applications/Xcode.app/Contents/Developer`；可通过 `DEVELOPER_DIR` 覆盖。需要完整 Xcode 和 iOS SDK。构建模拟器包不要求安装运行时，执行测试时才需要。

所有构建命令都会先重新生成共用页面及许可证。项目文件已经提交；新增 Swift 源文件时执行 `python3 scripts/ios-project.py`，重新生成 Xcode 文件引用与共享 scheme。Swift 包版本固定在新工程自身的 `Package.resolved`。模拟器保留本地签名，以便真实使用 Keychain；不要用 `CODE_SIGNING_ALLOWED=NO` 运行协议测试。

签名配置延续旧项目：

| 配置 | 身份 | App profile | Extension profile |
| --- | --- | --- | --- |
| Debug | Apple Development | snap-get development | snap-get extension development |
| Release | Apple Distribution | snap-get production | snap-get extension production |

- Team：`ZU6V838VRQ`
- App bundle ID：`net.boldman.instant-share`
- Extension bundle ID：`net.boldman.instant-share.ShareExtension`
- App Groups：`group.net.boldman.common`、`group.net.boldman.snapget`
- Keychain group：`$(AppIdentifierPrefix)net.boldman.common`
- Associated Domain：`applinks:dl.boldman.net`

开发 profile 必须包含测试设备。证书、私钥、密码及 profile 留在本机已有位置，不复制进仓库。本机开发 Keychain 锁定时，使用已有配置解锁：

```bash
asc signing keychain unlock \
  --keychain "$HOME/Library/Keychains/snapget-development.keychain-db" \
  --keychain-password-file "$HOME/Library/Developer/SnapGet/Signing/development/keychain-password" \
  --timeout 3600
```

可选环境变量：

| 变量 | 用途 |
| --- | --- |
| `SNAPGET_IOS_SOURCE_PACKAGES` | 指定可复用的 Xcode SourcePackages 缓存；无需指向旧工程 |
| `SNAPGET_IOS_BUILD_DIR` | 构建输出目录，默认 `native/ios/build` |
| `SNAPGET_IOS_EXPORT_OPTIONS` | 使用已有 ExportOptions.plist |
| `SNAPGET_IOS_EXPORT_METHOD` | 导出方式，默认 `app-store-connect`；须与 profile 类型一致 |
| `SNAPGET_IOS_SIMULATOR` | 测试使用的模拟器 UUID |
| `SNAPGET_PC_PYTHON` | 已安装桌面协议依赖的 Python，默认仓库 `.venv/bin/python` |

默认产物为 `build/derived-data/Build/Products/Debug-iphoneos/SnapGet.app`、`build/SnapGet.xcarchive` 和 `build/ipa/SnapGet.ipa`。App Store Connect IPA 用于上传分发；真机手动调试请在 Xcode 选择已注册设备，以 Debug 运行。本项目不会自动安装到手机或上传商店。

## 验证

```bash
pnpm typecheck
pnpm test
pnpm test:ios
pnpm test:ios <模拟器 UUID>
pnpm test:ios --upgrade <专用模拟器 UUID>
```

`test:ios` 先构建离线页面，再启动隔离的实际桌面 HTTP/TLS 服务，运行 XCTest 和真正启动 App 的 XCUITest，结束后关闭自己的 PC 服务。页面集成测试在真实 WKWebView 中点击电脑选项和发送按钮，验证图片、21 MiB 视频类型附件和普通文件传输后的 SHA-256，覆盖 Vue 响应式参数跨桥接路径；系统选取与分享仍需真机验收。UI 测试检查首页按钮、连续两次前后台切换、终止后的冷启动，避免仅在单测内创建网页控制器而漏掉应用入口错误。默认选择现有 iPhone 模拟器；只有运行时、没有设备时会创建 `SnapGet iOS Tests`。需要在 Xcode 安装 iOS Simulator runtime，也可以使用：

```bash
DEVELOPER_DIR=/Applications/Xcode.app/Contents/Developer \
  xcodebuild -downloadPlatform iOS -architectureVariant arm64
```

证据保存在 `build/tests/run-*/`，包括 XCTest result bundle、构建/测试日志和隔离 PC 文件。测试只删除固定测试 UUID 的信任；请在测试模拟器运行，不要用真实设备执行自动化协议测试。

`--upgrade` 会先在所选模拟器安装最小 SwiftUI 旧版测试包，运行并切到后台，确认已保存 `SwiftUI.AppSceneDelegate` 后再覆盖安装当前版本，全程保留 App 容器。该模式用于专用模拟器，旧场景的测试证据保存为同目录的 `legacy-scene.data`；测试包只模拟原版应用生命周期，不依赖旧工程。

模拟器协议测试不替代真机系统分享、局域网发现、摄像头、权限和 Universal Links 验收。人工测试清单见 `docs/IOS_ACCEPTANCE.md`；具体完成状态以该文件记录为准。
