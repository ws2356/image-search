<!--
Purpose: Separate verified implementation evidence from pending native and device work.
Author: GPT-6 (Codex)
Created: 2026-12-05
-->
# 实施记录

用户已于 2026-12-05 授权开始实施；按相对独立任务分别提交。当前执行功能优先方案，Vant 仍在最后阶段。

## 环境核查

- 本机有 HBuilderX 5.34、Java 17、Android SDK 36 / 37、Build Tools 36.0.0、ADB、Emulator 和 AVD `Medium_Phone_API_37.0`。
- 当前只有 Xcode Command Line Tools，没有可用的完整 Xcode，iOS 构建尚不可执行。
- 尚未找到已配置的本项目 DCloud 离线 SDK、App ID / AppKey 或发行签名材料。原生构建需要真实配置，不伪造凭据或把编译资源标为安装包。

## 任务与验证

| 独立任务 | 实现进度 | 验证 |
| --- | --- | --- |
| 最简 workspace、离线 UI 与 uni-app 容器 | 资源工程完成 | `pnpm typecheck`、33 项测试、`pnpm build` 通过；原生运行待验证 |
| PC 链接与接收清单契约 | 已实现纯 Core 解析及异常输入校验 | `pnpm typecheck`、33 项测试通过；真实 PC 链路待原生能力可用后验证 |
| 扫描 PC 分享二维码 | 已接入 uni-app 扫码桥及 SnapGet 分享链接识别 | `pnpm typecheck`、`pnpm build` 通过；相机实机操作待 App 原生基座验证 |
| 统一接收列表状态逻辑 | 已实现单项/多项共用模型、逐项重试、取消和进度汇总 | `pnpm typecheck`、33 项测试通过；真实下载仍待原生能力可用后验证 |
| 手机发送与信任状态机 | 待实施 | 待单元及真实 PC 模块兼容验证 |
| Android 原生能力与系统入口 | 待实施 | 待原生构建和模拟器联调 |
| iOS 能力与扩展集成 | 待实施 | 当前缺完整 Xcode |
| 双端功能验收 | 待实施 | 不以浏览器预览代替 |
| Vant 与视觉统一 | 最后阶段，未开始 | 功能验收后再实施 |

## 资源工程验证

- 扫码模块及 Android 相机权限已声明；URL 解析留在 DOM 页面，nvue 只返回扫描字符串。桥请求不再依赖 `crypto.randomUUID`，扫码有独立超时，页面销毁会拒绝未完成请求；40 项测试、类型检查和资源构建通过。
- `pnpm install` 已生成独立 workspace 锁文件；按 pnpm 11 的 `allowBuilds` 仅允许 esbuild 构建脚本，禁用不需要的 core-js 构建脚本。
- `pnpm build` 成功产出 `dist/ui`、内置 HTML / JS / CSS 和 `apps/mobile/dist/build/app`，包含 nvue 页面资源；这不代表 APK 已生成。
- 官方 WebView SDK 1.5.8 已内置，代码正文与上游下载内容的 SHA-256 一致，运行时无需 CDN。
- 类型检查覆盖 UI、Core 和测试；nvue 容器由 uni-app 资源编译检查，尚未经手机运行验证。
- `doctor` 会因缺少离线 SDK、App ID / AppKey 和完整 Xcode 返回失败，并输出各自缺项；未把这些缺项隐藏为成功。
