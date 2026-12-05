<!--
Purpose: Make environment-dependent Android release checks actionable without repeating verified automation.
Author: GPT-6 (Codex)
Created: 2026-12-05
-->
# Android 发布前验收

本清单针对 `net.boldman.snapget` 版本 `0.1.0`（versionCode `1`），DCloud 编译器与离线 SDK 均为 5.38。2026-12-05 的已通过自动化和证据目录见 [实施记录](./IMPLEMENTATION_STATUS.md)。iOS 不在本轮范围。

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

1. PC 与手机连接同一允许设备互访及 mDNS 多播的 Wi-Fi，PC 打开现有 SnapGet；确认其实际 HTTP/TLS 监听端口可被手机访问，排除访客网络隔离、防火墙和 VPN 路由影响。
2. 手机从其他应用系统分享一段唯一文本到 SnapGet；在“附近的电脑”点“重新搜索电脑”。
3. 应发现实际电脑名称和可达地址。选择载荷与电脑，输入 PC 显示的四位 PIN；PC 剪贴板应恰好收到该文本。
4. 再发送一个链接、一张图片和两张图片，应免 PIN；PC 内容/文件字节与数量应正确，不重复上传。
5. 删除手机的本地信任，再发送时应重新要求 PIN；错误 PIN 可修正重试。关闭 PC 后设备应离线，发送失败应明确反馈。
6. PC 生成文本、HTML、链接、图片、普通文件和混合清单，手机扫码领取；单项仍是一张卡片，多项各自操作。复制、打开链接、图片预览与逐项系统分享应成功。
7. 在进行中的传输取消，确认对话框后会话应结束，迟到回调不得恢复旧流程；断网后失败可完成退出。网络不明的发送不得自动重试。

可单独复核真实 PC 广播的协议测试：

```bash
pnpm test:device DEVICE_SERIAL --discovery
```

其发现断言使用实际 PC mDNS，其他传输部分使用 ADB reverse。通过后仍需完成上述完整 App 的真实 LAN 收发。

记录设备/Android 版本、PC 版本、网络类型、设备名称/地址、PIN 与免 PIN 结果、PC 收件结果、失败日志和截图。发现失败时保留双方日志，不修改生产代码绕过发现。

## 物理相机与系统分享授权

模拟器已验证原生虚拟相机实际解码和 PC 领取，权限拒绝、再次允许、预览和取消也有自动化。物理镜头复核：

1. 在系统设置撤销相机权限，点“扫描二维码”并拒绝：回到页面显示相机权限提示，可粘贴链接，不应停留黑屏。
2. 再点扫码并允许：应出现相机画面；扫描 PC 当前有效二维码，应自动进入统一接收列表并领取成功。返回键取消扫描应回到主界面并可再次扫描。
3. 扫描普通非 SnapGet 二维码，应提示链接不合法；扫描已过期的 PC 分享，应显示失败并允许完成退出。
4. 从实际相册分别分享一张和多张图片，覆盖 App 未运行及已运行状态；从浏览器分享文本/链接。发送给 PC 后核对内容和图片数量。
5. 接收图片/普通文件后点“分享此项”，在实际系统目标应用中保存或打开。返回 SnapGet 时其他已完成项仍可操作，后续完成退出不应使已经交付的副本丢失。

## HTTPS App Links 站点关联

2026-12-05 的站点检查未通过：关联文件被整站 301 重定向到另一个域名，最终 404。需要有站点部署权限的维护者发布已生成的文件：

```bash
pnpm android:links
pnpm android:links --check
adb -s DEVICE_SERIAL shell pm verify-app-links --re-verify net.boldman.snapget
adb -s DEVICE_SERIAL shell pm get-app-links net.boldman.snapget
```

将 `dist/website/.well-known/assetlinks.json` 部署到 `https://dl.boldman.net/.well-known/assetlinks.json`，直接返回 HTTPS 200 和 JSON，不经过域名重定向。文件的包名和 SHA256 必须与实际分发签名一致。设备应显示该域名验证成功，再从浏览器点击实际 PC 分享链接，确认冷启动和前台均交给 SnapGet。

Play App Signing 使用另一分发签名时，在站点文件中加入对应 SHA256，并核对 DCloud AppKey 对签名 SHA1 的要求。扫码和粘贴链接不依赖站点关联。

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

2026-12-05 已使用 bundletool 1.18.3 在 API 37 模拟器验证本地 AAB 分包安装与收发、相机权限回归；最终重建包另有混合清单领取与截图证据。以上命令用于后续构建复核。

本地生成和安装不代替商店分发验证。商店内测需要发布账号操作：核对实际分发证书，安装商店包，确认 DCloud 插件、离线页面、PIN 双向传输和域名关联。不要把本机签名库、密码、AppKey 或测试身份上传到代码仓库。
