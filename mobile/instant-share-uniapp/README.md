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

Android 需要 Java、Android SDK / ADB / Emulator、匹配版本的 DCloud 离线 SDK，以及实际申请的 DCloud App ID / AppKey。通过环境变量配置 `ANDROID_HOME`、`DCLOUD_ANDROID_SDK`、`DCLOUD_APP_ID`、`DCLOUD_APP_KEY`、`HBUILDERX_CLI`；不把签名材料或机器路径提交到仓库。

iOS 工具链配置、原生接入、构建和测试统一安排在 Vant 之后，届时配置完整 Xcode、对应 DCloud SDK 和签名；系统 Share Extension 是独立原生 target。具体可执行构建路径与已验证范围随实施进展记录在 [实施记录](./docs/IMPLEMENTATION_STATUS.md)。

## 文档

- [需求](./docs/REQUIREMENTS.md)
- [实施方案](./docs/IMPLEMENTATION_PLAN.md)
- [uni-app 工作原理](./docs/UNIAPP_WORKING_PRINCIPLES.md)
