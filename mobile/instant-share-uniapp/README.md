<!--
Purpose: Make functional development and native validation reproducible without relying on visual polish.
Author: GPT-6 (Codex)
Created: 2026-12-05
-->
# SnapGet uni-app

uni-app（Vue 3 / TypeScript）外壳 + 离线 Vue 页面 + 原生能力。实施顺序为 Android 功能与 PC 兼容验收 → Vant 与视觉统一 → iOS 原生接入、构建与测试；当前使用最少样式，不安装 Vant 或建立主题包。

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
```

`dev` 只验证浏览器界面，不模拟原生功能成功。`build` 先构建 `apps/ui`，将页面与官方 WebView SDK 内置到 `apps/mobile/src/hybrid/html`，然后编译 App 资源；不会生成 APK / IPA。`hybrid/html` 是生成目录，不提交。

uni-app 编译依赖固定为 `3.0.0-alpha-5020720260921001`，Vue 3.4.21、Vite 5.2.8，对齐本次核查到的 HBuilderX 5.34 内置依赖；不能只单独升级某个 DCloud 包。目标 SDK 与该编译器的兼容性仍需原生构建验证。

当前 `uni build` 的实际编译器标识为 `5.27 (vue3)`，安装的 HBuilderX 为 5.34；离线 SDK 必须按实际资源编译器匹配，尚未验证兼容。`test:native` 只验证 Android 可复用 Java 模块及真实 PC 密码协议，不需要 DCloud AppKey，前置条件见 [Android 模块说明](./native/android/README.md)。

## 架构

- `apps/mobile`：nvue 容器使用 `@onPostMessage` 接收实时消息，以 `evalJS` 返回结构化响应。
- `apps/ui`：标准 DOM 中的 Vue 页面、页面局部状态和最少共享样式。
- `packages/core`：不依赖 UI 或平台的协议契约、会话控制与数据转换。
- `scripts`：环境检查、UI 构建、资源嵌入及原生运行入口。
- `tests`：纯逻辑与协议兼容测试。

页面仅加载内置资源。原生密钥和文件内容不交给网页；后续原生接口仅暴露必要元数据及受控文件引用。

## 原生环境

`pnpm run doctor` 默认检查当前选定的 Android 本地离线打包路线。`pnpm run doctor resources` 只检查 Node/pnpm，不要求 DCloud 配置或原生工具链；`pnpm run doctor android-cloud` 检查云打包相关配置，不要求本地离线 SDK / AppKey。所有模式都暂时跳过 iOS；诊断通过只表示所列前置条件存在，不代表原生插件或打包已验证。

Android 本地离线打包需要 Java、Android SDK / ADB / Emulator、匹配版本的 DCloud 离线 SDK，以及实际申请的 DCloud AppID / 离线 AppKey。AppID `__UNI__9EE898B` 和 Android 包名 `net.boldman.snapget` 已写入 `apps/mobile/src/manifest.json`，作为项目标识的唯一来源；不需要重复设置 `DCLOUD_APP_ID`，若已有此环境变量则必须一致。本机私密配置可写入被 Git 忽略且权限限为当前用户的 `.env.local`，`doctor` 会读取 `DCLOUD_ANDROID_SDK`、`DCLOUD_APP_KEY`、`HBUILDERX_CLI` 和 `ANDROID_HOME`；也可通过环境变量覆盖。原生工程接入时还需将 manifest 中的标识同步到原生工程，并验证包名、签名与 AppKey 匹配。不把签名材料或机器路径提交到仓库。

AppID 是 DCloud 应用标识，与 Android 包名不同；离线 AppKey 配置在原生 SDK 中，要求 AppID、包名和签名证书 SHA1 与申请信息一致。它们用于 DCloud 工具链和 SDK 配置，不是 SnapGet 传输 API 的凭据；业务仍通过局域网直连 PC。申请标识/密钥或使用云打包涉及 DCloud 平台，但不能因此推断文件传输经过 DCloud，也不能据此承诺整个 SDK 完全没有联网行为。普通资源构建和现有 JVM 协议测试不需要离线 AppKey。

已在 manifest 根节点显式设置 `uniStatistics.enable: false`，关闭本项目不需要的 uni统计；注册 AppID 不代表需要开启统计服务。该配置仅针对 uni统计，不代替原生 SDK 的联网行为验证。配置方式见 [uni统计官方说明](https://uniapp.dcloud.net.cn/uni-stat-public)。

云打包是另一条由 HBuilderX 提交到 DCloud 服务生成安装包的路线，不能把本地离线 SDK / AppKey 当作其前置条件。本项目仍优先验证本地离线打包，云打包及原生插件兼容性尚未验证。以上区分于 2026-12-05 核对官方文档：[AppID 使用说明](https://uniapp.dcloud.io/dev/app/introduction.html)、[离线 AppKey 配置](https://nativesupport.dcloud.net.cn/AppDocs/usesdk/appkey.html)、[云端与离线发行入口](https://uniapp.dcloud.net.cn/quickstart)。

iOS 工具链配置、原生接入、构建和测试统一安排在 Vant 之后，届时配置完整 Xcode、对应 DCloud SDK 和签名；系统 Share Extension 是独立原生 target。具体可执行构建路径与已验证范围随实施进展记录在 [实施记录](./docs/IMPLEMENTATION_STATUS.md)。

## Android 签名与 AppKey

申请 Android 离线 AppKey 前即可本地生成签名证书，不需要先构建 APK。在本目录执行：

```bash
pnpm android:signing create
pnpm android:signing info
```

`create` 创建项目专用 RSA 3072 位 PKCS12 签名库（文件名 `snapget.keystore`，别名 `snapget`，有效期 10000 天）；目录已存在时拒绝覆盖。`info` 只读取现有签名并输出公开证书的 SHA1、SHA256 和 MD5，不重新生成密钥。将 AppID `__UNI__9EE898B`、包名 `net.boldman.snapget` 和输出的 SHA1 填入 DCloud Android 平台信息；若表单另外要求 MD5 / SHA256，使用同一次输出的对应值。这里是 APK 签名证书指纹，与 PC 配对使用的设备证书无关。

签名库、公开证书和随机密码文件保存在已忽略的 `native/android/signing.local/`，目录权限为 `700`，文件为 `600`；密码不打印、不放进命令行参数或 manifest。可通过 `SNAPGET_ANDROID_SIGNING_DIR` 指定已有父目录下的其他本机存储位置。妥善备份整个目录，后续构建继续使用同一签名身份。

按 DCloud 官方要求，离线 AppKey 不区分 debug / release，调试包也必须用申请时的签名证书。原生工程接入时需要显式为两种构建配置这一签名，不能直接使用 Android 默认 debug 签名；当前脚本只准备签名材料，还未接入 APK 构建。申请后的 AppKey 通过本机 `.env.local` 中的 `DCLOUD_APP_KEY` 配置，不提交到仓库。

## 文档

- [需求](./docs/REQUIREMENTS.md)
- [实施方案](./docs/IMPLEMENTATION_PLAN.md)
- [uni-app 工作原理](./docs/UNIAPP_WORKING_PRINCIPLES.md)
