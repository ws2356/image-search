<!--
Purpose: Explain uni-app build and runtime boundaries for the SnapGet mobile architecture.
Author: GPT-6 (Codex)
Created: 2026-12-05
-->

# uni-app 工作原理：从源码、构建产物到手机运行时

本文面向熟悉 Vue / 前端开发、希望理解 uni-app 如何生成和运行 App 的读者，重点解释 Android / iOS，也对比 H5 和小程序。

**uni-app 提供面向不同平台的编译器和运行时。相同源码会按目标平台生成不同产物，再交给对应的宿主执行。** “使用 Vue 写页面”并不意味着所有平台都在浏览器里执行，也不意味着所有页面都会变成原生控件。[1]

本文讨论传统 **uni-app（Vue 3 / TypeScript）**，以普通 `.vue` App 页面为主；`.nvue` 和 uni-app x 仅用于说明边界。项目背景见 [需求](./REQUIREMENTS.md) 和 [实施方案](./IMPLEMENTATION_PLAN.md)。截至本文编写时，本目录尚未搭建应用工程；文中的 SnapGet 架构与目录属于待评审方案，并非已经验证的实现。

## 1. 先区分三个容易混淆的概念

| 概念 | 发生在哪里 | 负责什么 |
| --- | --- | --- |
| 编译器（compiler） | 开发机或构建环境 | 解析 Vue / TS / 样式和项目配置，生成目标平台代码、资源及配置 |
| 运行时（runtime） | 用户终端 | 执行应用代码，提供组件、路由、生命周期和平台 API 的实现 |
| 宿主（host） | 浏览器、App 原生容器、小程序客户端 | 提供实际的 JS 执行环境、渲染环境和系统能力 |

Vue 3 版本的 uni-app 编译工具链基于 Vite；Vite 是构建工具，不是手机安装后仍要运行的开发服务器。TypeScript 的类型也不会让普通业务代码自动变成 Kotlin / Swift 原生代码。[1][2]

```mermaid
flowchart TB
    Source["源码：Vue / TS / CSS<br/>pages.json / manifest.json / 静态资源"]
    Compiler["uni-app 编译器<br/>根据目标平台转换"]
    Source --> Compiler
    Compiler --> Web["H5 产物<br/>HTML / JS / CSS / 资源"]
    Compiler --> App["App 应用资源<br/>逻辑脚本 / 视图资源 / 配置"]
    Compiler --> Mini["微信小程序产物<br/>JS / JSON / WXML / WXSS"]
    Web --> Browser["浏览器 + Web 运行时"]
    App --> Package["结合 DCloud 原生运行时<br/>插件 / 平台配置 / 签名进行打包"]
    Package --> Phone["Android / iOS App"]
    Mini --> WeChat["微信客户端<br/>小程序运行环境"]
```

图中的 App 分支有两个阶段：**生成应用资源，再生成原生安装或分发产物**。IDE 可以串联这两个阶段，但它们处理的输入和输出不同。[1][2][3]

## 2. 构建到底会产出什么

### 2.1 源码如何参与构建

| 输入 | 主要作用 |
| --- | --- |
| `App.vue`、入口文件 | 定义应用入口、应用生命周期和全局样式 |
| 页面与组件 `.vue` | 按目标平台编译模板、逻辑和样式 |
| `pages.json` | 声明页面、路由、窗口、导航栏等配置 |
| `manifest.json` | 声明应用标识和平台相关配置；部分设置要经过原生打包才能生效 |
| 静态资源、本地 HTML | 按资源规则复制或打包；本地网页可以随 App 离线内置 |
| UTS / 原生插件及 SDK | 补充平台能力，并参与相应的原生编译和集成流程 |

`pages.json` 中的页面注册与标准 Vue SPA 自行配置的前端路由不是同一层抽象；App 平台还涉及页面容器和原生窗口管理。平台特有代码、插件及配置需要分别处理，跨端复用不代表每个 API 都有相同能力。[1][2][4]

### 2.2 三类目标的产物

以下是代表性结构，用于识别产物职责，不是本项目已经生成的文件清单。目录名和文件组合会随工具版本、Vue 版本、构建选项变化，应以锁定版本的实际输出为准。[2]

```text
H5 发行资源
├── index.html
├── assets/                  # Vue 3 常见的 JS、CSS 和导入资源
└── static/                  # 项目静态资源，存在时复制

App 应用资源，通常位于 app-plus 目标目录
├── manifest.json            # 编译处理后的配置
├── app-service.js           # 应用逻辑入口，可能引用其他分块
├── app-config-service.js    # 页面和窗口等运行配置
├── __uniappview.html        # 普通 Vue 页面的视图入口
├── uni-app-view.umd.js       # Vue 3 常见的视图层运行库
├── app.css / 页面样式        # 按实际内容生成
├── static/
└── hybrid/html/             # 本地 HTML，项目包含时复制

微信小程序资源
├── app.js / app.json / app.wxss
├── pages/...                # 页面 JS、JSON、WXML、WXSS
└── common/...               # 公共依赖，按构建结果生成
```

旧版或 Vue 2 示例中经常出现 `app-view.js`，不要据此要求 Vue 3 构建必须有同名文件。App 资源也不是一份直接给浏览器部署的普通网站。[2]

路径还要区分工程形式：HBuilderX 普通项目常见 `unpackage/dist/{dev,build}/<平台>/`；CLI 项目常见 `dist/{dev,build}/<平台>/`。Web 的平台参数仍常称 `h5`，输出目录在部分工具版本中叫 `web`，旧版本或其他流程可能叫 `h5`。不要仅靠目录名判断构建是否正确。[2]

### 2.3 应用资源、WGT 与安装包的关系

| 产物 | 包含什么 / 用于什么 | 可以直接作为手机 App 安装吗 |
| --- | --- | --- |
| H5 发行目录 | 浏览器加载的站点资源 | 不能作为 APK / IPA 安装 |
| App 应用资源目录 | 供 DCloud App 运行时加载的代码与资源 | 不能，缺少原生宿主 |
| `.wgt` | 应用资源包，可由兼容的已安装运行时加载或用于资源更新 | 不能独立安装为 App |
| `.apk` | Android 安装包，包含原生代码、配置、资源等 | 可以，需满足设备、签名和系统要求 |
| `.aab` | Android 发布格式，由分发工具生成适合设备的 APK | 不能像普通 APK 一样直接安装 |
| `.ipa` | iOS App 分发包 | 需按对应签名和分发方式安装 |

App 资源和 WGT 的职责见官方工程说明；AAB 与 APK 的关系见 Android 官方文档。[2][5]

```mermaid
flowchart LR
    Code["Vue / TS 源码"] --> Compile["uni-app 资源编译"]
    Compile --> Resources["App 应用资源"]
    Resources --> WGT["可选：导出 WGT<br/>供兼容宿主使用"]
    Resources --> Assemble["原生构建与签名"]
    Runtime["DCloud 原生运行时 / SDK"] --> Assemble
    Plugin["原生插件 / 三方 SDK"] --> Assemble
    Config["权限 / 系统入口<br/>图标 / 包标识 / 签名"] --> Assemble
    Assemble --> Android["Android：APK / AAB"]
    Assemble --> IOS["iOS：归档 / IPA"]
```



# 3. App 安装后，代码在哪里运行

### 3.1 普通 `.vue` 页面的逻辑层与视图层

传统 uni-app 的 App-vue 页面采用逻辑层与视图层分离的架构。普通页面脚本主要进入逻辑层，运行在独立的 JS 环境；页面展示由 WebView 视图层完成，两侧通过框架通信。[1][6]

```mermaid
flowchart TB
    subgraph Installed["已安装的 Android / iOS App"]
        subgraph Service["逻辑层：独立 JS 环境"]
            Business["页面脚本 / 共享状态 / 业务逻辑"]
            UniAPI["uni API 与平台适配"]
            Business --> UniAPI
        end
        subgraph View["视图层：WebView"]
            Renderer["框架视图运行时"]
            DOM["DOM / CSS / 页面绘制"]
            RenderJS["可选 renderjs<br/>在视图层执行 JS"]
            Renderer --> DOM
            RenderJS --> DOM
        end
        Business -->|"状态变化 / 视图更新"| Renderer
        Renderer -->|"点击等交互事件"| Business
        UniAPI --> Native["原生运行时 / 原生插件"]
        Native --> System["Android / iOS 系统 API"]
        Native -->|"异步结果 / 事件"| Business
    end
```

这里的“独立”指不同执行环境，不应把图中每个框理解为一个固定的操作系统进程或线程。具体调度、线程及 WebView 进程安排由框架和系统实现决定。

这套架构有几项直接影响：[6][7]

- **普通逻辑层没有浏览器 DOM 环境**：不能在页面业务脚本里直接假设存在 `window`、`document`、`localStorage` 等 Web API。JS 语法兼容与浏览器 API 兼容是两回事。
- **更新界面需要跨层通信**：高频、大量数据传递会产生开销。响应式更新方便开发，但不代表数据传输、视图绘制没有成本。
- **视图层有自己的能力边界**：App-vue 可以用 `renderjs` 在视图侧操作 DOM 或运行适合的 Web 库；这不等于普通逻辑层也获得了 DOM。
- **原生 API 是另一条能力通道**：请求系统权限、访问平台服务或调用原生插件，通过运行时适配，不是把平台 API 变成浏览器标准。

例如，用户点击“开始接收”时，可以沿着下面的路径执行。图示描述合理的分层方式，不限定每个项目必须采用相同的状态管理库。

```mermaid
sequenceDiagram
    actor User as 用户
    participant View as WebView 视图层
    participant Logic as JS 逻辑层
    participant Native as 原生插件
    participant OS as 系统网络与文件 API
    User->>View: 点击开始接收
    View->>Logic: 派发交互事件
    Logic->>Logic: 校验状态并进入接收中
    Logic-->>View: 更新展示状态
    Logic->>Native: 请求下载，传入会话与文件标识
    Native->>OS: 发起网络请求并流式写入文件
    loop 传输期间，按需合并进度
        OS-->>Native: 已处理字节数
        Native-->>Logic: 进度事件
        Logic-->>View: 更新进度展示
    end
    Native-->>Logic: 完成，返回受控文件引用
    Logic-->>View: 展示完成与分享操作
```

### 3.2 `uni.*`、`plus.*` 和原生插件分别是什么

| 接口 / 技术 | 角色 | 使用边界 |
| --- | --- | --- |
| `uni.*` | 框架统一 API，例如页面导航、存储、网络 | 名字统一不保证所有平台都支持；检查单个 API 的平台说明 |
| `plus.*` | HTML5+ 的 App 扩展能力 | 属于相应 App 运行时，不能当成普通浏览器 API |
| UTS 插件 | 用 UTS 等方式封装平台能力 | Android / iOS 涉及 Kotlin / Swift 等原生实现与编译 |
| 原生语言插件 / SDK | 接入 Java、Objective-C 等原生生态及平台实现 | 需要匹配插件机制、平台配置及原生构建流程 |
| `renderjs` | 在 App-vue 视图层执行 JS | 用于视图侧操作；不能代替通用原生插件机制 |

普通 TypeScript 业务代码与 UTS 插件的编译路径不同。即使两者写法相似，也不能推导出“uni-app 把所有 TS 都编译成原生代码”。[1][4][7][8]

### 3.3 `.vue`、`.nvue` 与 uni-app x

| 路线 | App 页面如何渲染 | 与本文的关系 |
| --- | --- | --- |
| 传统 uni-app 的 `.vue` 页面 | 主要由 WebView 渲染，也可能混合原生组件 | 本文主要解释的通用 App-vue 模型 |
| 传统 uni-app 的 `.nvue` 页面 | 原生渲染，组件和样式有对应约束 | 可用于部分容器或页面；不能直接套用 DOM 组件库 |
| uni-app x | 独立演进的框架路线，App 侧以原生渲染为核心 | 不是本项目已选方案，不能用其机制解释传统 App-vue |

原生渲染与 WebView 渲染是不同实现，不宜仅凭“打出了 APK”判断。上表用于区分路线；uni-app x 的具体语言、编译和平台支持应单独查阅其文档。[1][9]

## 4. 它和纯前端 H5 有哪些本质区别

这里的“纯前端 H5”指由浏览器加载、只使用 Web 标准能力的页面；“uni-app H5”是 uni-app 编译到浏览器的目标；“uni-app App”是包含 DCloud 原生运行时的 Android / iOS 应用。[1]

| 维度 | 普通 Vue / Vant H5 | uni-app H5 | 传统 uni-app App-vue |
| --- | --- | --- | --- |
| 交付物 | HTML / JS / CSS / 资源 | 同样是站点资源，含相应框架适配代码 | App 资源与原生宿主共同组成安装 / 分发产物 |
| 宿主 | 浏览器 | 浏览器 | DCloud 原生运行时与系统 |
| 逻辑与渲染 | 标准页面脚本和 DOM 在浏览器环境内；可另用 Worker | Web 目标不采用 App-vue 的独立逻辑层架构 | 普通逻辑层与 WebView 视图层分离 |
| DOM 访问 | 页面脚本可以直接访问 | 浏览器端可用，但依赖 DOM 的代码不一定可跨端 | 普通逻辑层不可直接访问；视图侧另有机制 |
| 原生能力 | Web API 及浏览器允许的范围 | 映射到浏览器支持的能力 | 可通过框架、插件接入平台 API |
| 网络调用 | `fetch` / XHR 等受浏览器安全模型约束 | Web 请求同样受浏览器约束 | 原生网络通道与 WebView 内的 `fetch` 是不同路径 |
| 路由与生命周期 | 浏览器 URL、SPA 路由及页面事件 | 在 Web 中适配 uni-app 页面模型 | 应用生命周期、页面栈、原生容器与系统入口 |
| 发布更新 | 部署资源；用户刷新与缓存影响生效时间 | 同左 | 原生变更需重新打包；兼容资源可按更新机制替换 |
| 离线运行 | 需要缓存、Service Worker 等相应设计 | 也需要相应离线设计 | 可以内置页面资源；远程功能是否可用取决于其依赖 |

架构和能力边界见 [1][6][8]；浏览器网络规则见 [10]；原生变更和运行基座的关系见 [11]。

### 4.1 为什么“放进 App 的网页”仍可能遇到 CORS

**决定网络行为的是请求实际走哪条通道，不是界面看起来像网页还是 App。** 运行在 WebView 中的页面如果仍使用 `fetch` / XHR，相关浏览器安全规则并不会因为外面有一个 App 图标就自动消失。[10]

```mermaid
flowchart TB
    UI["用户在界面中发起操作"]
    UI --> Fetch["网页 fetch / XHR"]
    UI --> Bridge["调用受控桥接接口"]
    Fetch --> WebRules["WebView / 浏览器网络通道<br/>同源与 CORS 等规则"]
    WebRules --> Server["PC 服务"]
    Bridge --> Plugin["原生网络插件<br/>应用自己的请求与信任策略"]
    Plugin --> OSRules["系统网络栈<br/>平台网络策略 / TLS 校验"]
    OSRules --> Server
```


结合本项目需求，PC 传输涉及配对所得对端公钥的校验、应用层签名和文件流式 I/O。实施方案把这些能力放进原生模块；不能用“Vant 页面能在浏览器打开”证明完整协议已经可用，也不能通过关闭证书校验来代替配对信任。

### 4.2 为什么 Vant 不能因为“都是 Vue”就直接跨端

Vue 组件依赖的不只是 Vue API，还可能依赖 DOM、浏览器事件、布局和 CSS 行为。Vant 官方明确未针对 uni-app 做适配，不保证各组件在 uni-app 下可用；这也不表示每个组件都必然失败。[13]

把标准 Vue / Vant 页面放进本地 HTML WebView，能够为它提供正常的浏览器 DOM 环境，但需要额外处理 App 能力桥接、容器生命周期及移动端兼容。这正是本项目待评审方案选择独立 UI 工程的原因。

## 5. 对照本项目：为什么拟采用两套前端构建

实施方案中的结构是：

1. `apps/ui`：标准 Vue 3 / Vant 页面，构建出普通 HTML / JS / CSS。
2. `apps/mobile`：uni-app 外壳，管理 App 生命周期、系统入口、权限协调和本地网页容器。
3. 原生模块：负责局域网发现、安全身份、协议所需网络与文件能力。

这是本项目的架构选择，不是所有 uni-app 应用的固定结构。普通 uni-app 页面完全可以直接使用适合 uni-app 的组件，不额外嵌入完整的 Vant 网页。

```mermaid
flowchart TB
    UISource["apps/ui<br/>Vue 3 + Vant"]
    UIAssets["普通网页产物<br/>index.html / JS / CSS / 字体"]
    ShellSource["apps/mobile<br/>uni-app 外壳"]
    Embed["将 UI 产物纳入外壳资源<br/>例如 hybrid/html"]
    AppAssets["uni-app App 应用资源"]
    NativeBuild["原生构建与签名"]
    UISource -->|"标准 Web 构建"| UIAssets
    UIAssets --> Embed
    ShellSource --> Embed
    Embed -->|"uni-app 资源编译"| AppAssets
    AppAssets --> NativeBuild
    Runtime["DCloud 运行时 / 平台 SDK"] --> NativeBuild
    Plugins["原生能力插件 / 系统分享入口"] --> NativeBuild
    NativeBuild --> App["SnapGet Android / iOS App"]
```

构建顺序要保证 UI 产物先进入外壳的资源输入，再编译和打包外壳；最终检查 App 内的 HTML、脚本、样式和字体都能从本地正确加载。资源路径与路由模式需要适配实际本地加载方式，不应默认沿用网站根路径。

### 5.1 运行时多了一个什么边界

在这条路线里，**Vant UI 的业务展示脚本运行在内嵌 HTML 的浏览器环境中**，并非编译进普通 uni-app 页面的逻辑层。因此需要把第 3 节的常规页面模型与这里的内嵌网页区分开。[6][14]

```mermaid
flowchart TB
    subgraph App["SnapGet 主应用：拟议运行结构"]
        Entry["系统入口<br/>启动 / 分享 Intent / 链接"]
        Shell["uni-app 外壳与控制器<br/>生命周期 / 权限协调 / 会话管理"]
        Container["页面或原生容器<br/>管理内嵌 WebView"]
        UI["内嵌 HTML WebView<br/>标准 Vue 3 / Vant<br/>DOM / CSS / 页面局部状态"]
        Bridge["项目定义的受控消息桥<br/>请求 / 响应 / 事件"]
        Native["原生模块<br/>发现 / 身份 / 配对 / 传输 / 文件"]
        Entry --> Shell
        Shell --> Container
        Container -->|"加载包内 UI 资源"| UI
        UI <-->|"界面操作与状态"| Bridge
        Bridge <--> Shell
        Shell <--> Native
    end
    Native <--> PC["局域网 PC"]
    Native <--> OS["系统能力与应用存储"]
    Extension["iOS Share Extension<br/>独立原生 target / 执行环境"]
    Extension <-->|"按扩展机制交接数据"| OS
```

容器选 App-vue、App-nvue 还是其他受支持的集成方式，会影响实际通信接口与页面结构，第一阶段需要验证；图中并未把它固定为某种已实现方式。iOS Share Extension 有独立生命周期，不能直接视为主应用内的一个 uni-app 页面。[14][15]

建议沿用实施方案中的职责划分：UI 只保留页面交互和展示状态；共享传输状态由会话控制器管理；身份和信任持久化经 Repository 访问；文件内容留在原生流式通道中。这样 UI 销毁时不会把密钥、文件和会话的生命周期混在一起。

### 5.2 消息桥为什么需要专门验证

框架提供通信入口，不等于已经提供适合传输业务的完整协议。官方组件文档区分：[14]

- `<web-view>` 的普通 `@message`：在后退、组件销毁、分享等特定时机接收网页消息，不能假设每次发送都实时交付。
- App-nvue 的 `@onPostMessage`：提供实时消息事件，有对应的平台和容器限制，不能直接套用到 App-vue。
- 网页 SDK、原生 WebView 接口等其他通信机制：需要按选定容器、版本和双向调用方式验证，不能把它们视为同一个接口。

因此本项目的实时进度与操作通道必须在最小原型中验证。应先确认请求与事件都能及时到达，再实现完整 UI；不能等用户退出页面时才收到“取消传输”的消息。

```mermaid
sequenceDiagram
    participant UI as 内嵌 Vant 网页
    participant Shell as 外壳桥接与会话控制器
    participant Native as 原生传输模块
    UI->>Shell: ready，声明桥接协议版本
    Shell-->>UI: 当前会话快照与可用能力
    UI->>Shell: 请求开始传输，携带 requestId
    Shell->>Shell: 校验来源、参数及会话状态
    Shell->>Native: 开始任务
    Shell-->>UI: 响应 requestId 与 taskId
    loop 任务执行期间
        Native-->>Shell: taskId 对应的进度
        Shell-->>UI: 当前会话的进度事件
    end
    UI->>Shell: 取消请求，携带 requestId 与 taskId
    Shell->>Native: 取消任务
    Native-->>Shell: 任务最终结果
    Shell-->>UI: 最终状态
    UI->>Shell: 页面退出，释放订阅
```

上图是项目应验证的通信契约，不是某个 uni-app API 的原样调用。请求 ID 负责关联响应，任务 ID 负责关联进度；重载后先取快照，再继续订阅，避免只靠零散事件恢复页面。

还要验证取消与完成竞态、旧会话的迟到回调，以及页面销毁后的订阅清理。桥接只传必要的元数据和受控文件引用，不反复传整份 Base64 文件；原生私钥也不应交给网页。具体线程切换和耗时工作调度需由插件实现明确处理，异步接口本身不保证工作已离开 UI 线程。

## 6. 开发运行、调试基座和正式发行是什么关系

**运行基座本身就是一个安装在手机或模拟器上的原生 App**，里面预置 DCloud 运行时及一组能力；开发工具把编译后的应用资源送进去运行。[11]

| 场景 | 能说明什么 | 尚不能说明什么 |
| --- | --- | --- |
| 浏览器运行 `apps/ui` | 标准 Vue / Vant 页面可以加载，交互和布局可检查 | 原生插件、系统分享入口、局域网发现和完整 PC 协议可用 |
| uni-app 标准运行基座 | 资源可在该基座已有能力范围内运行 | 已包含项目新增插件、包标识、权限或 SDK 配置 |
| 含项目能力的自定义基座 / 对应原生调试构建 | 可在接近项目原生配置的环境中联调 | 正式签名、发行配置和商店分发已正确 |
| 正式发行包 | 可以检查真实打包内容、签名及安装运行结果 | 所有真机型号和局域网环境均已覆盖 |

变更是否要重建，可以按“是否改变宿主原生能力或配置”判断：[4][11][16]

| 变更 | 一般需要什么 |
| --- | --- |
| 页面文案、样式、普通 JS 逻辑 | 重新编译或热刷新资源；最终仍要验证发行构建 |
| 原生插件、SDK、原生入口或影响打包的权限配置 | 重新执行相应原生构建 / 集成，资源刷新不足以生效 |
| UTS 插件实现 | 按平台和工具支持执行原生编译；部分流程支持增量运行，不能当成普通 JS 替换 |
| 发布 WGT 资源更新 | 运行时和原生能力必须兼容；不能靠资源包给旧宿主添加新的原生模块 |

自定义基座是为调试服务的构建，不是可直接交付用户的正式包。HBuilderX 编译器、DCloud SDK、插件及原生工具链应按已验证组合管理；基座能运行之后，还需用最终 APK / iOS 发行构建验证。

## 7. 遇到问题时，先定位在哪一层

| 现象 | 优先排查 |
| --- | --- |
| H5 正常，App 页面报 `document is not defined` | 依赖 DOM 的代码是否进入普通 uni-app 逻辑层 |
| 资源构建成功，但没有 APK | 是否只完成了 uni-app 资源编译，尚未执行原生打包 |
| 浏览器 UI 正常，包内页面白屏 | UI 产物是否入包、本地 URL 和资源路径是否正确；查看目标 WebView 错误 |
| 网页请求 PC 出现跨域问题 | 实际是否还在走网页 `fetch`；不能只检查外壳是否为 App |
| 页面退出时才收到消息 | 是否误把普通 `@message` 用作实时桥接 |
| 新插件在开发环境中找不到 | 当前运行的基座是否真的包含插件，导入与平台集成方式是否匹配 |
| 原生请求仍然连接失败 | 分别检查地址可达性、系统网络策略、权限、TLS 和应用层协议 |
| 页面回来后进度丢失或重复更新 | 会话是否由合适的控制器持有，快照恢复和订阅清理是否正确 |

这些排查项来自前述架构边界和本项目方案，不代表已复现的问题。实施时应记录资源构建、基座联调、发行包验证各自的证据，避免把不同阶段的成功互相替代。

## 8. 官方参考资料

资料于 2026-12-05 核对。涉及 API 支持、产物路径、插件编译和打包环境的细节，应以项目最终锁定版本的官方说明及实际验证为准；本文不指定尚未验证的 HBuilderX / SDK 版本。

1. **DCloud：uni-app 组成和跨端原理**。编译器、运行时、平台适配与渲染路线。`https://uniapp.dcloud.io/tutorial/`
2. **DCloud：工程简介**。项目文件、输出目录、Vue 2 / Vue 3 产物与 WGT。`https://uniapp.dcloud.net.cn/tutorial/project`
3. **DCloud：Android 原生工程配置 / 离线 SDK 集成**。原生工程、运行时库及插件集成。`https://nativesupport.dcloud.net.cn/AppDocs/usesdk/android.html`
4. **DCloud：UTS 插件开发**。原生插件编译、运行及平台差异。`https://uniapp.dcloud.net.cn/plugin/uts-plugin.html`
5. **Android：About Android App Bundles**。AAB 发布格式与 APK 生成。`https://developer.android.com/guide/app-bundle`
6. **DCloud：性能优化专题**。逻辑层 / 视图层分离及通信开销。`https://uniapp.dcloud.net.cn/tutorial/performance.html`
7. **DCloud：renderjs**。视图层 JS 与 DOM 操作的支持边界。`https://uniapp.dcloud.net.cn/tutorial/renderjs.html`
8. **DCloud：在 uni-app 中使用 HTML5+**。`plus.*` 与 App 平台能力。`https://uniapp.dcloud.net.cn/tutorial/use-html5plus.html`
9. **DCloud：uni-app x 是什么**。与传统 uni-app 不同的框架路线。`https://uniapp.dcloud.net.cn/uni-app-x/`
10. **WHATWG：Fetch Standard**。浏览器请求、同源和 CORS 协议。`https://fetch.spec.whatwg.org/`
11. **DCloud：App 平台真机运行**。标准基座、自定义基座和需要打包生效的配置。`https://uniapp.dcloud.io/tutorial/run/run-app.html`
12. **Android：Network security configuration**。明文流量、信任锚和证书等网络策略。`https://developer.android.com/privacy-and-security/security-config`
13. **Vant：官方 FAQ**。“是否支持在 uni-app 中使用”。`https://github.com/youzan/vant/blob/main/packages/vant/docs/markdown/faq.zh-CN.md`
14. **DCloud：web-view 组件**。本地 HTML、网页通信、`@message` 与 App-nvue 实时事件。`https://uniapp.dcloud.net.cn/component/web-view.html`
15. **Apple：Understand How an App Extension Works**。扩展的生命周期和通信边界。`https://developer.apple.com/library/archive/documentation/General/Conceptual/ExtensibilityPG/ExtensionOverview.html`
16. **DCloud：WGT 包**。资源更新与原生配置变更的区别。`https://doc.dcloud.net.cn/hbuilderv/publish/wgt.html`
