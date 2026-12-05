<!--
Purpose: Explain the single source for SnapGet's offline visual design.
Author: GPT-6 (Codex)
Created: 2026-12-05
-->
# SnapGet theme

`theme.css` 集中定义颜色、字号、间距、圆角、安全区和 Vant 变量。页面 CSS 只负责布局，通过 `--sg-*` 引用设计常量。先导入 `vant/lib/index.css`，再导入本包，最后导入页面样式。

DM Sans 和 JetBrains Mono 的 Latin 可变字体通过固定版本的 Fontsource 包随安装包构建，不从网络加载。中文使用平台系统字体回退。等宽字体只用于 PIN、设备标识和链接等内容；普通正文使用 DM Sans 与中文回退。

在项目根目录执行 `pnpm install`、`pnpm build`，构建脚本将字体与 UI 一起内置到 uni-app 的 `hybrid/html`。修改 token 后需要重建 APK 才会更新安装包中的样式。
