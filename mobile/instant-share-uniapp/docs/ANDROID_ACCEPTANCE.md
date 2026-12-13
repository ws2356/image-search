<!--
Purpose: Make environment-dependent Android release checks actionable without repeating verified automation.
Author: GPT-6 (Codex)
Created: 2026-12-05
-->
# Android 发布前验收

本清单针对 `net.boldman.snapget` 版本 `0.1.0`（versionCode `1`），DCloud 编译器与离线 SDK 均为 5.38。截至 2026-12-06 的已通过自动化和证据目录见 [实施记录](./IMPLEMENTATION_STATUS.md)。iOS 不在本轮范围。

## 准备最终安装包

在 `mobile/instant-share-uniapp` 中执行：

```bash
pnpm run doctor
pnpm package:android release apk
adb devices
adb -s DEVICE_SERIAL install -r native/android/app/build/outputs/apk/release/app-release.apk
```

使用已经登记 DCloud AppKey 的签名身份。安装到有现有数据的手机前备份必要文件；不需要清除 App 数据。完整 App 的主要自动化在 API 37 模拟器完成，Android 12 真机已验证平台能力，以下项目用目标真机上的最终 release 包复核。

## 外部 PC 局域网发现和传输

当前障碍：测试 Android 自身的系统 NSD 广播能够发现；真实 PC 广播在当前宿主网络超时，曾有多播 `No route to host`。不把模拟器宿主地址直连或 ADB reverse 当作外部 LAN 验收。

1. PC 与手机连接同一允许设备互访及 mDNS 多播的 Wi-Fi，PC 打开已包含本轮 `/transfer/file` 与 `/features` 扩展的 SnapGet；确认其实际 HTTP/TLS 监听端口可被手机访问，排除访客网络隔离、防火墙和 VPN 路由影响。普通文件发送需要更新 PC，原有文本/图片协议保持兼容。
2. 手机从其他应用系统分享一段唯一文本到 SnapGet；在“附近的电脑”点“重新搜索电脑”。
3. 应发现实际电脑名称和可达地址。选择载荷与电脑，输入 PC 显示的四位 PIN；PC 剪贴板应恰好收到该文本。
4. 分别发送一个链接、一张图片和一个普通文档，应免 PIN；PC 内容/文件字节与数量应正确，不重复上传。普通文件保存到 Downloads，中文名保留，同名文件避让，空文件也可交付。
5. 从首页右上角齿轮进入设置，删除该电脑的本地信任；返回首页再发送时应重新要求 PIN，错误 PIN 可修正重试。关闭 PC 后设备应离线，发送失败应明确反馈。
6. PC 生成文本、HTML、链接、图片、普通文件和混合清单，手机扫码领取；单项仍是一张卡片，多项各自操作。复制、打开链接、图片预览与逐项系统分享应成功。
7. 在进行中的传输取消，确认对话框后会话应结束，迟到回调不得恢复旧流程；断网后失败可完成退出。网络不明的发送不得自动重试。

可单独复核真实 PC 广播的协议测试：

```bash
pnpm test:device DEVICE_SERIAL --discovery
```

其发现断言使用实际 PC mDNS，其他传输部分使用 ADB reverse。通过后仍需完成上述完整 App 的真实 LAN 收发。

记录设备/Android 版本、PC 版本、网络类型、设备名称/地址、PIN 与免 PIN 结果、PC 收件结果、失败日志和截图。发现失败时保留双方日志，不修改生产代码绕过发现。

## 功能查询与旧版电脑兼容

在目标真机与实际 LAN 复核以下项目；模拟器与隔离 PC 服务的自动化证据另见实施记录。准备旧版 PC（查询接口返回 404 或 405；旧版 POST 兜底路由会使 GET 查询返回 405）、不支持普通文件的 PC（返回 `false`）和新版 PC（返回 `true`）；可用同一电脑顺序安装不同版本，但每次须完全退出旧接收进程并重新发现。

1. 分别用卡片“从文件 App 选文件”和其他 App 系统分享进入，选择普通文件及图片/文档混合批次，再选择旧版或不支持的电脑发送。提示应包含目标名称和“请更新电脑端软件后重试”，PC 不弹 PIN 或收件窗口，图片也不提前上传。
2. “返回选择电脑”后，内容、缩略图/文本预览与原选择仍在。改选支持普通文件的另一台电脑应重新查询，首次要求 PIN，确认后全部文件正确交付。
3. 在失败页保持内容，升级并重启原 PC 后点“重试”，应重新查询并成功发送；既有信任不能跳过查询。未开始上传的失败重试无需“可能重复发送”的确认。
4. 让目标离线、断开网络、返回除 404/405 外的非 200 状态（如 503）或无效查询响应，提示应为“无法确认电脑是否支持此功能，请检查连接后重试”，不能误报需要更新。恢复网络后重试可成功。
5. 在“正在确认电脑功能”阶段取消，再返回或切换电脑，迟到结果不能恢复旧发送；查询期间取消后返回仍保留待发送内容。
6. 向旧 PC 发送文本、链接和纯图片，首次 PIN、免 PIN 与原有扫码领取继续可用，不要求功能查询接口存在。
7. 记录两端版本、首次/已信任状态、查询 HTTP 结果、PC PIN 与上传请求是否出现、保留内容及重试结果。HTTP 查询只用于能力提示，后续传输的签名和固定公钥 TLS 验证必须保持。

## 物理相机与系统分享授权

模拟器已验证原生虚拟相机实际解码和 PC 领取，权限拒绝、再次允许、预览和取消也有自动化。物理镜头复核：

1. 在系统设置撤销相机权限，点“扫描二维码”并拒绝：回到页面显示允许相机权限后重试的提示，不应停留黑屏，也不应提示粘贴分享链接。
2. 再点扫码并允许：应出现相机画面；扫描 PC 当前有效二维码，应自动进入统一接收列表并领取成功。返回键取消扫描应回到主界面并可再次扫描。
3. 扫描普通非 SnapGet 二维码，应提示链接不合法；扫描已过期的 PC 分享，应显示失败并允许完成退出。
4. 从实际相册分享一张图片，从文件 App 分享一个普通文件；分享多张图片或混合附件应明确提示每次只能分享一项且不添加内容，覆盖 App 未运行及已运行状态；从浏览器分享文本/链接。中间卡片应自动填入并选中新内容，图片显示缩略图，文本/链接直接展示，其他文件显示类型图标；选择电脑发送后核对 PC 字节和数量。
5. 接收图片/普通文件后点“分享此项”，在实际系统目标应用中保存或打开。返回 SnapGet 时其他已完成项仍可操作，后续完成退出不应使已经交付的副本丢失。

## 卡片内选择内容

1. 点击“发送到电脑”卡片的“选择内容”，弹窗应提供“从相册选照片或视频”“从文件 App 选文件”“粘贴剪贴板内容”。点击取消、遮罩或系统返回键仅关闭弹窗。
2. 相册应允许单选一张照片或一个视频，并自动返回卡片。照片显示缩略图和文件名，视频显示类型图标和文件名，发送后核对原始文件字节。选择后“选择内容”按钮禁用，卡片右上角 × 可删除内容，删除后按钮恢复；取消系统选择不产生待发送卡片。
3. 从文件 App 分别单选文档、压缩包、文本文件和图片，不能多选。文本文件预览有长度限制，HTML 不执行，其他文件显示对应图标；预览不改变发送的原文件。
4. 分别复制文本、链接和系统支持的图片 URI 后粘贴。仅点击粘贴时读取剪贴板，空内容有明确提示；链接按文本展示，不请求网页内容。

## 首页与设置导航

1. 首页“接收电脑分享”卡片仅展示扫码入口，不出现手动粘贴分享链接的输入框或“领取分享”按钮；首页不展示“已信任的电脑”卡片。
2. 点击右上角齿轮进入设置页，应显示已信任设备、名称与标识；没有信任设备时显示首次 PIN 验证的说明。
3. 分别使用设置页“返回首页”和 Android 系统返回键，应回到首页，保留待发送内容、内容选择和电脑选择，不退出 App。
4. 在设置页删除本地信任，应立即更新列表或显示空状态；再次向该设备发送需要重新验证。系统链接唤起的既有接收入口继续可用。
5. 已有待发送内容时重新搜索电脑，内容应保持；外部新分享应被拒绝并提示先删除原内容，保留原内容及活跃传输。点击 × 删除或完成发送应清理暂存原件和缩略图。
6. 三种入口分别选择实际 PC 发送，核对首次 PIN 与免 PIN、原始字节及数量。附件伴随说明文字时以附件为准，多个附件应被拒绝，忽略的附带说明文字数量应在卡片中提示。

## HTTPS App Links 站点关联

2026-12-05 的站点检查未通过：关联文件被整站 301 重定向到另一个域名，最终 404。需要有站点部署权限的维护者发布已生成的文件：

```bash
pnpm android:links
pnpm android:links --check
adb -s DEVICE_SERIAL shell pm verify-app-links --re-verify net.boldman.snapget
adb -s DEVICE_SERIAL shell pm get-app-links net.boldman.snapget
```

将 `dist/website/.well-known/assetlinks.json` 部署到 `https://dl.boldman.net/.well-known/assetlinks.json`，直接返回 HTTPS 200 和 JSON，不经过域名重定向。文件的包名和 SHA256 必须与实际分发签名一致。设备应显示该域名验证成功，再从浏览器点击实际 PC 分享链接，确认冷启动和前台均交给 SnapGet。

Play App Signing 使用另一分发签名时，在站点文件中加入对应 SHA256，并核对 DCloud AppKey 对签名 SHA1 的要求。扫码不依赖站点关联。

## AAB 本地分包与商店分发

`pnpm package:android release aab` 会验证 AAB 的 JAR 签名及项目证书指纹。使用 Google 官方 bundletool 1.18.3 可本地生成并安装设备分包，密码通过文件读取：

```bash
java -jar /path/to/bundletool-all-1.18.3.jar validate \
  --bundle=native/android/app/build/outputs/bundle/release/app-release.aab
java -jar /path/to/bundletool-all-1.18.3.jar build-apks \
  --bundle=native/android/app/build/outputs/bundle/release/app-release.aab \
  --output=native/android/app/build/outputs/bundle/release/app-release.apks \
  --connected-device --device-id=DEVICE_SERIAL \
  --ks=native/android/signing.local/snapget.keystore --ks-key-alias=snapget \
  --ks-pass=file:native/android/signing.local/password.txt \
  --key-pass=file:native/android/signing.local/password.txt --overwrite
java -jar /path/to/bundletool-all-1.18.3.jar install-apks \
  --apks=native/android/app/build/outputs/bundle/release/app-release.apks \
  --device-id=DEVICE_SERIAL
adb -s DEVICE_SERIAL shell pm path net.boldman.snapget
```

2026-12-05 的 APK / AAB 分包安装与收发、相机权限及内容选择回归证据见实施记录。以上命令用于后续构建复核。

本地生成和安装不代替商店分发验证。商店内测需要发布账号操作：核对实际分发证书，安装商店包，确认 DCloud 插件、离线页面、PIN 双向传输和域名关联。不要把本机签名库、密码、AppKey 或测试身份上传到代码仓库。
