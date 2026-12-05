<!--
Purpose: Record the approved cross-platform implementation approach.
Author: GPT-5 (Codex)
Created: 2026-12-04
-->

# uni-app 实现方案

用户已于 2026-12-05 授权按本方案开始实施。需求见 [REQUIREMENTS.md](./REQUIREMENTS.md)，任务与实际验证见 [IMPLEMENTATION_STATUS.md](./IMPLEMENTATION_STATUS.md)；相对独立的任务分别提交。

本轮最新范围为完成 Android 功能与 Vant 阶段，iOS 暂不实施。下文 iOS 阶段保留为后续方案，不属于本轮交付或验收前置条件。

## 1. 技术路线

采用 **uni-app（Vue 3 / TypeScript）App 外壳 + 本地 Vue 3 页面 + 原生插件**。按 2026-12-05 最新调整，先用最少样式完成 Android 功能及 PC 兼容验证，再接入 Vant 4 并完成视觉统一，之后实施 iOS 原生接入、构建和测试。

- 功能阶段使用本地 Vue 3 页面的基础 HTML 控件，只编写保障可读、可点击和基本布局所需的少量共享样式；暂不安装 Vant、不还原截图、不建设完整主题体系。
- Vant 官方 FAQ 明确表示未针对 uni-app 适配，不保证各组件可用。因此从功能阶段起即使用标准 DOM 的本地 WebView 承载页面，Android 功能验收后在同一页面工程中接入 Vant，不假设直接导入 uni-app App 页面就能兼容。
- uni-app 负责 App 生命周期、WebView 容器、链接入口、权限协调和原生插件调用；本地 Vue 页面负责主应用展示与交互，最终使用 Vant 统一组件和样式。
- 页面资源随安装包离线内置，不依赖远端网站；浏览器开发模式可验证 UI，不能代替原生联调。
- 原生模块负责 mDNS、设备身份、安全存储、加密、固定对端公钥的 HTTPS、流式文件 I/O 和系统分享。
- 原生插件按 DCloud 支持的 UTS/原生插件机制接入 Kotlin / Swift；先用最小闭环验证调试基座和发行包均能装载，再固定插件和构建方式。
- 使用现有 PC 原生传输接口，不要求 PC 开 CORS、信任浏览器证书或新增接口。

代价：多一个本地 WebView 和消息桥，UI 调试与原生调试分开；Android / iOS 系统分享入口及安装包仍需要原生工程。保留这条容器路线，使后续 Vant 接入沿用已验证的桥接和业务层；Vant 本身不作为功能阶段的依赖。该路线已获授权实施，原生插件和打包能力仍按阶段 1 实测。

## 2. 分层与目录

所有新增工程位于 `mobile/instant-share-uniapp/`，以 pnpm workspace 管理：

```text
apps/mobile/          uni-app 外壳、入口、权限和 WebView 生命周期
apps/ui/              标准 Vue 3 功能页面与最小共享样式，Android 功能验收后接入 Vant
packages/core/        领域模型、收发状态机、协议契约及依赖接口
packages/theme/       Vant 阶段建立：唯一设计 token 源、CSS 变量及 Vant 映射
uni_modules/          原生能力插件及 Kotlin / Swift 实现
native/               Android / iOS 打包工程、平台分享入口
scripts/              环境检查、调试、构建、打包脚本
tests/                协议兼容和状态机测试
```

- 按实施阶段创建实际需要的目录和依赖；功能阶段不创建空的主题包或提前封装通用组件体系。
- `core` 负责发现 → 信任/复访 → 传输 → 完成/失败/取消，收发流程分别维护状态；通过依赖接口调用原生能力。
- 原生密钥不传给 UI；文件通过受控句柄或临时 URI 引用，不将完整文件转成 Base64 反复过桥。
- 桥接请求包含请求 ID、方法、参数和结构化结果；进度与设备变化以事件推送。处理 ready 握手、订阅解绑、取消、重入和旧会话回调。
- 首阶段验证 App 中双向消息及实时事件，不把后退或销毁时才触发的消息行为当作实时传输通道。
- 本地可信页面才能调用桥接方法；外部链接交由系统打开，HTML 预览禁用脚本和原生桥。
- 页面局部交互使用本地状态；共享会话使用轻量响应式 store；身份和设备信任通过 Repository 持久化。

## 3. 页面与系统入口

- 主应用：首次引导、信任设备管理、扫码、领取/连接中、统一接收卡片列表、错误页。单项和多项共用接收页；单项仅显示一张对应类型的卡片，不创建单项专属全屏详情页。
- 发送流程：卡片内选择内容或系统分享进入、内容预览与设备选择、PIN、传输、完成/失败；两种入口复用原生暂存与发送队列。选择内容弹窗包含相册、文件 App、剪贴板，外部分享自动选中新增内容；取消选择保留原内容。
- 功能阶段使用文本、输入框、按钮、简单列表和进度数值；PIN 使用普通输入框，操作使用直接可见的按钮和系统提示。样式仅覆盖基本间距、换行、可用的点击区域及安全区；采用系统字体，不实现自定义键盘、动画、装饰性阴影或截图级排版。
- 接收结果从功能阶段起即使用统一卡片列表，卡片只需最简分组和边框；单项、多项与逐项操作的行为要求不延后，不设置批量分享按钮。
- Vant 阶段再按实际需要接入 Button、Cell、SwipeCell、Popup、PasswordInput、NumberKeyboard、Loading、Progress、Dialog、Toast 等组件，替换基础控件并统一映射主题变量；不提前仿制这些组件。
- Vant 阶段建立设计 token，基于现有浅色设计统一主色和层级，覆盖 DM Sans、等宽字体、中文回退、卡片与操作栏；字体资源随包提供。
- Android 原生分享入口处理 `ACTION_SEND` / `ACTION_SEND_MULTIPLE`、Content URI 读取授权和安全暂存；接收结果通过 FileProvider 与系统分享面板输出。
- iOS 在 Vant 阶段完成后复用同一套 Vue / Vant 页面，再接入平台能力、构建和测试；系统 Share Extension 是独立原生 target，优先复用现有 `ISFromMobile` / Common 模块及扩展流程，不能假设 uni-app 主应用页面可直接成为系统扩展。
- 冷启动与前台链接进入都解析现有分享链接。Android App Links / iOS Universal Links 的包名、签名和站点关联配置在发布前验证，不改变现有 PC 二维码格式。

## 4. 协议与原生能力

| 能力 | Android 优先实现 | iOS 对应实现 |
| --- | --- | --- |
| 发现 | NSD/mDNS、TXT 解析、多地址回退；按目标系统要求申请局域网相关权限 | Bonjour / Network.framework、局域网权限 |
| 身份 | 安全保存 P-256 私钥、生成包含现有设备 UUID OID 的证书、DER ECDSA-SHA256 签名 | Keychain / Security，复用现有身份格式 |
| 信任 | 对齐 PC 的 X25519、HKDF、AES-GCM、HMAC 配对认证和证书交换 | CryptoKit / 现有实现 |
| 传输 | 原生 HTTP 协商、固定对端公钥的 HTTPS、原始图片请求体、文件流与取消 | URLSession、对端公钥校验 |
| 分享 | 系统入站分享、系统出站分享、剪贴板、文件临时授权 | Share Extension、系统分享面板、剪贴板 |

使用成熟密码库处理系统版本缺失的能力，不自行实现算法；具体库和最低 Android 版本在兼容性验证后锁定，iOS 先对齐现有 iOS 15 基线。协议测试固定 nonce、密钥和输入，验证编码及签名格式，而非仅验证“双方都能解密”。

复访只有确认为信任失效时进入重新配对；不对超时等结果不明的上传自动重试，避免 PC 重复收取。多文件接收保留成功项，按现有领取语义处理重试，不承诺断点续传。

## 5. 调试与打包脚本

在本目录 `scripts/` 提供下列入口，并通过 `pnpm` 命令统一调用：

| 脚本 | 用途 |
| --- | --- |
| `doctor.sh` | 默认检查 Android 离线打包环境；支持 `resources` / `android-cloud` 模式，按路线检查 SDK 和 AppID / AppKey；当前跳过 iOS，iOS 阶段再补工具链检查 |
| `dev.sh` | 启动本地 Vue UI 开发环境；功能阶段不依赖 Vant |
| `debug-android.sh` | 优先选择或启动 Android AVD，等待设备可用；构建/连接包含原生插件的调试基座，运行 App 并输出日志；支持指定 AVD 或 ADB 设备及真机 |
| `build.sh` | 构建本地 Vue UI 资源与 uni-app App 资源，校验资源路径和插件配置；Vant 阶段纳入组件与主题资源 |
| `package-android.sh` | 调用配置好的原生发行构建，产出 APK / AAB；区分 debug / release 并验证签名配置 |
| `debug-ios.sh` | Vant 之后的 iOS 阶段提供：启动配置好的 iOS 调试工程/基座 |
| `package-ios.sh` | Vant 之后的 iOS 阶段提供：原生工程归档及导出 IPA，包含 Share Extension，检查签名与 entitlements |

Web 资源构建成功不代表 APK/AAB 已生成。Android 原生发行构建优先走本地 SDK / Gradle 工程；第一阶段核实所选插件在该路径可用。HBuilderX、DCloud SDK、签名材料和产物目录通过参数/环境变量配置，不能在脚本里写死本机路径，也不上传密钥。打包脚本不自动提交应用商店。

AppID 是 DCloud 应用标识，离线 AppKey 是本地 SDK 配置项，Android 需匹配 AppID、包名和签名 SHA1；二者不是业务传输接口的凭据。资源构建不要求离线 AppKey；若选择云打包，也不应要求本地离线 SDK / AppKey，需另行验证其账号、签名和原生插件流程。用途与模式区别见 [README](../README.md)。

## 6. 实施顺序与验收

1. **兼容性闭环**：初始化最小 workspace、WebView、基础 Vue 页面与插件，不接入 Vant 或完整主题包。使用简单按钮、输入框和状态文本，优先在 Android 模拟器验证实时桥接、发现现有 PC、PIN 配对、签名及 TLS 传输，并验证本地 APK 构建。先排查模拟器限制并尝试适用工具，仍无法完成的项目交由人工测试；若技术路线本身不成立，先反馈具体障碍再调整。
2. **Android 功能**：使用基础控件和最少样式，完成双向分享、系统入口、统一接收列表、信任管理、取消与清理；补齐打包和调试脚本，验证 release APK 安装运行。
3. **Android 功能验收**：在未引入 Vant 的 Android 版本上执行下列核心检查，补齐协议和状态机测试、README、锁文件及签名配置检查；记录模拟器、真机和人工测试结果，明确尚未完成的验证。功能阻塞先解决，视觉效果不作为这一阶段的验收条件。
4. **Vant 与视觉统一**：Android 核心功能验收通过后，再安装 Vant、建立 `packages/theme`、映射主题变量和内置字体，按截图逐页替换基础控件并调整样式。沿用已验证的业务状态机、原生能力和桥接契约；完成后在 Android 安装包中回归关键收发流程、系统入口、取消、错误处理及交互布局，更新构建及验证记录。
5. **iOS 接入、构建与测试**：Vant 阶段完成后复用 Vue / Vant 页面，接入 iOS 原生能力、分享扩展、链接及权限，补齐调试和打包脚本；验证同一 PC 的双向传输、主应用与独立扩展、签名归档及安装包中的交互布局。iOS 工具链配置、构建与测试均放在此阶段，不作为前面阶段的前置条件。

阶段 1～3 的交付标准是 Android 功能完整且可以操作；允许视觉朴素，但不省略进度、错误、重试、取消、权限处理或单项 / 多项接收语义。Vant 组件选型、品牌视觉、字体和完整主题集中到阶段 4；iOS 接入、构建与测试集中到阶段 5。

核心检查：

- 既有配对、复访、删除信任后配对与错误 PIN 保持 PC 协议兼容，两端都核对结果；本轮普通文件发送使用新增 PC 文件接口，需同步更新 PC。
- 手机发送文本、链接、单图、多图和普通文件；验证相册、文件 App、剪贴板入口以及系统分享自动填入/预览；PC 发出文本、HTML、链接、图片、普通文件和混合清单。
- 校验证书 UUID/OID、签名 DER/Base64URL、信封与 `pairing_auth`；测试错误对端公钥被拒绝。
- 覆盖多地址、二维码过期/取消、断网、部分失败、权限拒绝、取消后的迟到回调、冷热启动入口与临时文件清理。
- 纯逻辑使用 Vitest；协议兼容使用真实 PC Python 模块和固定测试向量；网络、系统时钟等外部边界才替换测试依赖。
- Android 优先用模拟器验证系统分享、返回键、安全区及 release APK 安装运行；受设备或系统限制的项目补充真机/人工测试；阶段 5 再验证 iOS 主应用和独立扩展，不能以网页预览代替。
- 分别用单个文本、链接、图片、普通文件和混合多项清单进入接收流程，确认全部留在同一卡片列表页面，且每项独立操作。

已确认按 Android 功能与验收 → Vant → iOS 接入、构建与测试的顺序实施；采用同一内置 WebView 承载最简页面和最终 Vant 页面，iOS 保留独立原生分享扩展且本轮暂缓。2026-12-05 追加卡片内内容选择和普通文件发送需求：Android 复用 Content URI 暂存，电脑端增加签名流式 `/transfer/file`，文件保存到 Downloads；既有文本、图片与接收协议保留。

## 7. 模拟器优先的调试与自动化

按以下顺序推进，不将界面操作困难直接转为人工任务：

1. **现有工具**：使用 Emulator + ADB 启动、安装、打开分享链接、注入系统分享 Intent、截图、读取界面层级及日志；验证实际点击、输入和返回操作。App WebView 可按需启用调试，在开发环境使用已有浏览器自动化能力。
2. **开源扩展**：现有工具不足时，按障碍选择工具并验证；优先固定版本、项目内记录使用方式，不同时引入多套功能重叠的框架。
3. **人工测试**：仍无法自动完成时，给出具体操作步骤、预期结果、构建版本、已验证范围和障碍；人工优先复核该项目，不要求重新执行整套测试。

| 候选工具 | 用途 | 使用条件 |
| --- | --- | --- |
| Mobile MCP（`mobile-next/mobile-mcp`） | 模拟器截图、界面树、点击/输入/滑动、启动 App 和链接 | 需要运行中的模拟器及 ADB；先验证基础 WebView 控件，Vant 阶段回归组件的可识别性 |
| Maestro（`mobile-dev-inc/Maestro`） | 将已跑通的关键路径固化为可重复的界面测试；可选 MCP 操作 | 验证当前 Java/CLI 版本及混合页面支持；按需引入 |
| Peekaboo（`openclaw/Peekaboo`） | 获取 SnapGet PC 弹窗截图、检查可访问性、点击和输入 | macOS 需要相应屏幕录制、辅助功能及输入权限；验证 pywebview 控件可识别性 |

截至 2026-12-04，本机已有 Android Emulator 37.3.10、AVD `Medium_Phone_API_37.0`，ADB 服务可正常启动；本轮查询时没有运行中的模拟器。以上三种开源工具已查阅官方仓库，尚未安装或验证；已查阅 `plugin-management` 技能及插件目录，未发现已连接且可直接满足本项目界面自动化需求的工具，因此优先评估本地开源方案。

模拟器联调需分别检查：

- PC 的 HTTP/TLS 地址是否从模拟器可达，以及 mDNS/NSD 是否能发现宿主机或局域网中的 PC；按模拟器版本和网络配置实测。
- 必要时使用仅限开发的地址配置验证后续配对与传输，明确标记其未覆盖自动发现；不改 PC 协议，不将测试地址做成正式功能。
- 注入现有分享链接可验证领取与接收；真实相机扫描 PC 二维码单独验收，不能由链接注入代替。
- 读取 PC PIN、操作弹窗和核对 PC 剪贴板/文件结果，优先使用可访问性或截图自动化；无法可靠完成时保留人工步骤。
- 发布前对模拟器难以覆盖的真实相机、局域网环境和平台分享行为做针对性的真机/人工复核。

## 官方兼容性参考

- Vant 官方 FAQ，“是否支持在 uni-app 中使用”：`https://github.com/youzan/vant/blob/main/packages/vant/docs/markdown/faq.zh-CN.md`。
- uni-app 本地 WebView、消息通信和原生交互：`https://uniapp.dcloud.net.cn/component/web-view.html`。
- uni-app HTML5+ 调用与逻辑层限制：`https://uniapp.dcloud.net.cn/tutorial/use-html5plus.html`。
- Android Emulator 网络能力与版本说明：`https://developer.android.com/studio/run/emulator-networking`。
- Mobile MCP：`https://github.com/mobile-next/mobile-mcp`。
- Maestro：`https://github.com/mobile-dev-inc/Maestro`。
- Peekaboo：`https://github.com/openclaw/Peekaboo`。
- 以上资料于 2026-12-04 核对；插件打包路径须在阶段 1 以实际构建验证。
