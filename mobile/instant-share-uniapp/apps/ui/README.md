<!--
Purpose: Keep browser development distinct from native feature validation.
Author: GPT-6 (Codex)
Created: 2026-12-05
-->
# 离线 Vue / Vant UI

在 workspace 根运行 `pnpm dev`。标准 Vue 3 页面运行于浏览器 DOM 或 App 内嵌 WebView。基础控件版本完成 Android 功能验证后，已接入固定版本 Vant 4.10.2，使用 Button、Field、Progress、Loading、NoticeBar、Tag、Icon、Dialog、Toast、ActionSheet。PIN 使用四位数字 Field，配合系统键盘和清晰标签。

`packages/theme` 是设计 token 与 Vant 变量的唯一来源；`src/style.css` 负责布局。DM Sans / JetBrains Mono 的 Latin 可变字体随包加载，中文使用系统字体。构建后组件和字体不依赖 CDN；许可证随资源嵌入 `hybrid/html/licenses`。

`NativeBridge` 按请求 ID 关联响应并管理超时和释放。浏览器不具备原生能力时明确报错，不使用假设备或假传输结果。

`ApplicationController` 管理页面桥接订阅、原生可用状态和快照版本，拒绝旧请求响应覆盖较新的进度事件。`App.vue` 展示引导、待发送分享、设备选择、PIN、信任管理和统一接收卡片列表。单项、多项使用同一页面；重试、复制、分享等操作均按单项执行，失败/取消不隐藏已完成项。

中间发送卡片通过 ActionSheet 选择相册、文件 App 或显式读取剪贴板。原生选择器和系统分享统一写入 inbox，控制器自动选中新内容；设备发现刷新保留用户当前选择。缩略图通过受控 FileProvider URI 加载，文本/链接及限长文本文件预览按纯文本展示，其余使用类型图标。选择设备后才开始传输；取消系统选择器不清除已有预览。

外部链接仅允许标准 HTTP(S)。富文本使用无脚本、无网络、无表单的隔离 iframe；图片预览通过原生返回的 FileProvider URI。页面不接收私钥或任意文件路径。

`pnpm build` 以相对路径生成可内置的离线资源。网络、密钥、文件和会话逻辑不写入组件。

`pnpm test:app emulator-5554` 通过实际 debug APK 回归 UI 和原生协议；`--release` 通过 Android 可访问性操作发行包。具体已验证版本与证据目录见根目录实施记录。
