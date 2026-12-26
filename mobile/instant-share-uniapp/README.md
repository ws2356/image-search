<!--
Purpose: Make the shared SnapGet Android and iOS apps' development, packaging and acceptance reproducible.
Author: GPT-6 (Codex)
Created: 2026-12-05
-->
# SnapGet uni-app

共享离线 Vue / Vant 页面 + Android uni-app 外壳 + iOS WKWebView 原生宿主。Android 和 iOS 使用同一套页面、消息契约及会话快照。Android 构建与验收见 [实施记录](./docs/IMPLEMENTATION_STATUS.md)；本轮补齐的 iOS 工程、签名打包和测试见 [iOS 说明](./native/ios/README.md) 与 [iOS 验收](./docs/IOS_ACCEPTANCE.md)。

## 开发

需要 Node.js 22+ 和 pnpm 11.17.0。在本目录执行：

```bash
pnpm install --frozen-lockfile
pnpm run doctor
pnpm run doctor resources
pnpm dev
pnpm typecheck
pnpm test
pnpm test:native
pnpm build
pnpm test:device emulator-5554
```

## 版本递增

在本目录运行脚本，默认同时递增 Android 和 iOS；每个平台各自读取当前语义版本，并将自己的构建号加 1：

```bash
python3 scripts/bump-version.py --patch
python3 scripts/bump-version.py --minor --platform ios
python3 scripts/bump-version.py --major --platform android --no-commit
```

`--major`、`--minor`、`--patch` 必须选择一个。脚本会更新 Android manifest，以及 iOS Xcode 工程和工程生成器；默认创建只包含版本文件的 Git commit。传入 `--no-commit` 或设置 `NO_COMMIT=1` 可跳过提交。

`dev` 只验证浏览器界面，不模拟原生功能成功。`build` 先构建 `apps/ui`，将页面与官方 WebView SDK 内置到 `apps/mobile/src/hybrid/html`，然后编译 App 资源；不会生成 APK / IPA。`hybrid/html` 是生成目录，不提交。

uni-app 编译依赖统一固定为 `3.0.0-alpha-5030820261124002`，Vue 3.4.21、Vite 5.2.8；不能只单独升级某个 DCloud 包。

当前 `uni build` 的实际编译器标识为 `5.38 (vue3)`，已与官方 Android SDK `5.38.82692_20261125` 完成 debug / release APK 构建。`test:native` 验证 Android 可复用 Java 模块与真实 PC 的配对、上传和下载协议；`test:device` 在指定 Android 设备上验证平台模块。这两种测试不需要 DCloud AppKey，前置条件与验收边界见 [Android 模块说明](./native/android/README.md)。

## 架构

- `apps/mobile`：Android nvue 容器使用 `@onPostMessage` 接收实时消息，以 `evalJS` 返回结构化响应。
- `apps/ui`：标准 DOM 中的 Vue / Vant 页面与页面局部状态。
- `packages/core`：不依赖 UI 或平台的协议契约、会话控制与数据转换。
- `packages/theme`：唯一设计 token、Vant 变量映射、离线 DM Sans / JetBrains Mono 字体与系统中文回退。
- `native/android/security`、`protocol`：密码协议、证书、配对客户端与固定公钥的流式 HTTPS。
- `native/android/platform`：Keystore 身份、信任仓库、NSD、Content URI 暂存与原生会话控制器。
- `native/android/app`：DCloud 宿主、原生插件适配、系统分享和链接入口。
- `native/ios`：App / Share Extension 共同使用 WKWebView 加载内置页面，Swift 会话层接入共享身份、配对、mDNS、流式传输及 iOS 系统能力；不依赖 iOS DCloud SDK / AppKey。
- `scripts`：环境检查、UI 构建、资源嵌入及原生运行入口。
- `tests`：纯逻辑与协议兼容测试。

页面仅加载内置资源。原生私钥不交给网页；文件以受控句柄引用，Android 图片预览使用 FileProvider URI，iOS 使用限长缩略图 data URL。原生会话独立于 WebView 生命周期；页面重建后读取带版本的快照，进度和发现结果通过事件更新。单项与多项接收共用卡片列表，已完成项可在其余项目失败或取消后继续操作。

在 App 内扫描二维码，或用系统相机扫描后打开 SnapGet 链接，都会直接开始接收并显示进度。新的分享会自动从设置页或上次结果页切换到新会话。若正在传输，新链接会等当前会话结束后自动开始。右上角齿轮进入设置页，展示已信任的电脑并支持删除本地信任。设置页返回按钮和 Android 返回键均回到首页，保留待发送内容与设备选择。

中间“发送到电脑”卡片支持从相册选照片或视频、从文件 App 选文件或粘贴剪贴板；外部系统分享自动填入并选中同一卡片。图片显示缩略图，文本/链接按文字展示，其他文件显示类型图标；常见文本文件另有限长预览。每次只选择并发送一项内容；有待发送内容时禁用“选择内容”，点击卡片右上角 × 删除后可重新选择。相册和文件选择器均为单选，外部系统分享的多个附件会明确拒绝。选择电脑后发送。视频和普通文件上传需同步更新本仓库电脑端（新增签名 `/transfer/file`），保存在电脑 Downloads；原有文本与图片上传保持兼容。

普通文件每次发送前，原生控制器通过发现所得 HTTP 地址查询 `GET /api/instant-share/v1/features?feature=mobile_to_pc.file_upload`，已信任电脑也重新查询。只有严格布尔 `true` 才进入配对和上传；404/405、不支持或缺少功能项提示更新目标电脑，其他 HTTP 状态、网络或无效响应单独提示连接问题。可直接“重试”，或“返回选择电脑”并保留内容、预览及选择。查询可取消，结果不缓存，既有纯图文和领取流程继续使用原协议。

停留在上一轮完成、失败或取消页面时，新的有效系统分享会结束旧会话并回到待发送页面，自动选中新内容；选择电脑后点击“发送到选中的电脑”即可发送。无新内容的普通唤起或读取失败的分享保留原结果页；正在配对或传输的会话继续保留，新内容进入待发送列表。

## 原生环境

`pnpm run doctor` 默认检查 Android 本地离线打包路线。`pnpm run doctor resources` 只检查 Node/pnpm，不要求 DCloud 配置或原生工具链；`pnpm run doctor android-cloud` 检查云打包相关配置，不要求本地离线 SDK / AppKey；`pnpm run doctor ios` 单独检查 iOS 工具链。诊断通过只表示所列前置条件存在，不代表安装包已验证。

Android 本地离线打包需要 Java、Android SDK / ADB / Emulator、匹配版本的 DCloud 离线 SDK，以及实际申请的 DCloud AppID / 离线 AppKey。AppID `__UNI__9EE898B` 和 Android 包名 `net.boldman.snapget` 已写入 `apps/mobile/src/manifest.json`，作为项目标识的唯一来源；不需要重复设置 `DCLOUD_APP_ID`，若已有此环境变量则必须一致。原生 Gradle 工程和资源准备脚本从该 manifest 读取标识。本机私密配置放在被 Git 忽略且权限为 `600` 的 `.env.local`，环境变量可覆盖相同配置。不把签名材料或机器路径提交到仓库。

| 配置 | 用途 |
| --- | --- |
| `DCLOUD_ANDROID_SDK` | 已解压、与资源编译器匹配的官方 Android 离线 SDK 根目录 |
| `DCLOUD_ANDROID_LIBS` | 可选：SDK 示例中含 `uniapp-v8-release.aar` 及所需模块的 libs 目录；默认自动查找 |
| `DCLOUD_PROPERTIES_XML` | 可选：官方示例 `assets/data/dcloud_properties.xml`；默认自动查找 |
| `DCLOUD_APP_KEY` | 与本项目 AppID、包名及 APK 签名 SHA1 对应的离线 AppKey |
| `ANDROID_HOME` / `ANDROID_SDK_ROOT` | Android SDK 路径，安装 SDK 36 与 Build Tools 36.0.0 |
| `SNAPGET_ANDROID_SIGNING_DIR` | 可选：已有签名目录，默认 `native/android/signing.local` |
| `HBUILDERX_CLI` | 可选：使用 HBuilderX CLI 时指定；本地 Gradle 打包脚本不依赖它 |

在官方 [Android SDK 下载页](https://nativesupport.dcloud.net.cn/AppDocs/download/android.html) 获取 SDK；不能用 HBuilderX 安装目录代替 SDK。本机路径只配置到 `.env.local`。

## Android 调试和打包

配置好 SDK 后执行：

```bash
pnpm build
pnpm android:prepare
pnpm debug:android
pnpm debug:android --serial R28M324N4HM
pnpm debug:android --avd Medium_Phone_API_37.0
pnpm package:android release apk
pnpm package:android release aab
```

`debug:android` 默认使用已运行的模拟器，或启动本机第一个 AVD；没有 AVD 时才选择已连接真机。支持显式设备/AVD，安装调试 APK、启动应用并显示日志。打包脚本先构建离线页面，再准备 DCloud 资源并调用 Gradle；debug / release 共用登记 AppKey 的签名身份。APK 与 AAB 产物都会验证签名及证书指纹；实际商店分发和站点关联另行验收。没有 SDK 时脚本明确失败，不生成占位安装包。

正式 APK、模拟器/真机验证结果和未完成项以 [实施记录](./docs/IMPLEMENTATION_STATUS.md) 为准。

AppID 是 DCloud 应用标识，与 Android 包名不同；离线 AppKey 配置在原生 SDK 中，要求 AppID、包名和签名证书 SHA1 与申请信息一致。它们用于 DCloud 工具链和 SDK 配置，不是 SnapGet 传输 API 的凭据；业务仍通过局域网直连 PC。申请标识/密钥或使用云打包涉及 DCloud 平台，但不能因此推断文件传输经过 DCloud，也不能据此承诺整个 SDK 完全没有联网行为。普通资源构建和现有 JVM 协议测试不需要离线 AppKey。

已在 manifest 根节点显式设置 `uniStatistics.enable: false`，关闭本项目不需要的 uni统计；注册 AppID 不代表需要开启统计服务。该配置仅针对 uni统计，不代替原生 SDK 的联网行为验证。配置方式见 [uni统计官方说明](https://uniapp.dcloud.net.cn/uni-stat-public)。

云打包是另一条由 HBuilderX 提交到 DCloud 服务生成安装包的路线，不能把本地离线 SDK / AppKey 当作其前置条件。本项目仍优先验证本地离线打包，云打包及原生插件兼容性尚未验证。以上区分于 2026-12-05 核对官方文档：[AppID 使用说明](https://uniapp.dcloud.io/dev/app/introduction.html)、[离线 AppKey 配置](https://nativesupport.dcloud.net.cn/AppDocs/usesdk/appkey.html)、[云端与离线发行入口](https://uniapp.dcloud.net.cn/quickstart)。

## iOS 调试和打包

需要完整 Xcode。iOS 复用本机原 SnapGet 的开发/发行证书与描述文件，App 和 Share Extension 是独立 target。bundle ID、App Group 和 Keychain 组保持一致，允许覆盖安装并保留既有身份和信任。

```bash
pnpm run doctor ios
pnpm build:ios
pnpm debug:ios
pnpm package:ios archive
pnpm package:ios export
pnpm test:ios
```

`debug:ios` 构建开发签名真机 App；在 Xcode 打开 `native/ios/SnapGet.xcodeproj`、选择已注册设备即可运行。`archive` / `export` 生成发行归档和 App Store Connect IPA，不上传商店。测试需要安装 iOS Simulator runtime，并使用仓库 `.venv/bin/python` 的桌面协议依赖。详细配置、产物路径与人工测试步骤见 [iOS 说明](./native/ios/README.md)。

新 iOS 工程不依赖 `mobile/instant-share`。你完成 [人工验收](./docs/IOS_ACCEPTANCE.md) 后可以废弃旧工程，仍需保留共用的 `mobile/ios-packages`。

## Android 签名与 AppKey

申请 Android 离线 AppKey 前即可本地生成签名证书，不需要先构建 APK。在本目录执行：

```bash
pnpm android:signing create
pnpm android:signing info
```

`create` 创建项目专用 RSA 3072 位 PKCS12 签名库（文件名 `snapget.keystore`，别名 `snapget`，有效期 10000 天）；目录已存在时拒绝覆盖。`info` 只读取现有签名并输出公开证书的 SHA1、SHA256 和 MD5，不重新生成密钥。将 AppID `__UNI__9EE898B`、包名 `net.boldman.snapget` 和输出的 SHA1 填入 DCloud Android 平台信息；若表单另外要求 MD5 / SHA256，使用同一次输出的对应值。这里是 APK 签名证书指纹，与 PC 配对使用的设备证书无关。

签名库、公开证书和随机密码文件保存在已忽略的 `native/android/signing.local/`，目录权限为 `700`，文件为 `600`；密码不打印、不放进命令行参数或 manifest。可通过 `SNAPGET_ANDROID_SIGNING_DIR` 指定已有父目录下的其他本机存储位置。妥善备份整个目录，后续构建继续使用同一签名身份。

按 DCloud 官方要求，离线 AppKey 不区分 debug / release，调试包也必须用申请时的签名证书。两种 APK 已验证使用同一项目签名。申请后的 AppKey 通过本机 `.env.local` 中的 `DCLOUD_APP_KEY` 配置，不提交到仓库。

## 完整 Android App 验证

先连接模拟器的 `AndroidWifi` 网络，安装项目生成的 debug APK，再执行：

```bash
pnpm test:app emulator-5554
```

此测试操作完整 App 的 DOM、实时原生桥及系统分享面板，验证首次 PIN、错误重试、免 PIN 图片发送、各类型统一接收列表和逐项操作、部分失败及取消；还会验证设置入口与返回、信任管理、来源弹窗、系统照片/文件选择及取消、剪贴板文本/链接/图片、普通文件自动填入与原始字节交付，以及相机拒绝提示、再次允许、原生预览及返回取消。测试 APK 提供实际跨应用 Content URI 授权和 Android 系统 NSD 广播；PC 使用仓库内实际协议服务，包含本轮普通文件扩展。网络通过模拟器宿主地址 `10.0.2.2`，不使用 ADB reverse。外部 LAN 的 PC 广播和物理相机需单独检查，不能由该测试替代。

安装 release APK 后可执行 `pnpm test:app emulator-5554 --release`。它使用 Android 可访问性控件和 ADB 截图，不要求发行包开启 WebView 调试。测试会重启 SnapGet，仅删除固定测试 UUID 的旧信任；请在没有待处理会话的测试模拟器运行。证据保存在 `native/android/app/build/app-tests/run-*`，PC 的身份、剪贴板与文件均隔离在该目录；测试结束停止自己的服务及测试 APK。

## Android App Links

```bash
pnpm android:links
pnpm android:links --check
```

生成 `dist/website/.well-known/assetlinks.json`，包名来自 manifest，SHA256 来自当前本地 APK 签名身份。将文件配置到 `dl.boldman.net` 的同名路径，使用 HTTPS、`200` 和 `application/json` 直接响应，避免整站重定向覆盖此路径。部署后运行内容检查，并在设备执行 `adb shell pm verify-app-links --re-verify net.boldman.snapget`、`adb shell pm get-app-links net.boldman.snapget`。使用 Play App Signing 时，还须加入商店实际分发签名的 SHA256。

2026-12-05 实测站点目前将关联文件重定向到 `aurora.boldman.net` 后返回 404，因此自动打开 App 尚未验收。App 内扫码不依赖站点关联。站点部署不由 APK 构建脚本执行。

## 文档

- [需求](./docs/REQUIREMENTS.md)
- [实施方案](./docs/IMPLEMENTATION_PLAN.md)
- [实际进度与证据](./docs/IMPLEMENTATION_STATUS.md)
- [Android 发布前验收](./docs/ANDROID_ACCEPTANCE.md)
- [uni-app 工作原理](./docs/UNIAPP_WORKING_PRINCIPLES.md)
- [iOS 架构与打包](./native/ios/README.md)
- [iOS 人工验收](./docs/IOS_ACCEPTANCE.md)
