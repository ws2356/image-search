<!--
Purpose: Explain ownership and device verification of Android capabilities independently of DCloud.
Author: GPT-6 (Codex)
Created: 2026-12-05
-->
# Android 平台能力

本模块只依赖 Android API、AndroidX 与 `protocol`，不依赖 Vue / DCloud。完整 App 和测试 APK 复用相同实现。

- `IdentityRepository` 在 Android Keystore 创建不可导出的 P-256 私钥，持久化设备 UUID 和 PC 兼容证书；到期续签保留公钥。
- `TrustRepository` 用 `AtomicFile` 持久化已认证的对端证书；UI 只获得名称、设备标识和发现端点标识。
- `DiscoveryService` 浏览 `_instantshare._tcp.`，解析 TXT 和地址，串行 resolve；关闭时释放 NSD 与多播锁。PC 未广播身份 UUID，已配对端点关联到证书后仍须通过 TLS 固定公钥认证。
- `ShareStore` 从授权 Content URI 流式暂存图片，向页面返回不透明句柄。输入采用文本、链接、图片优先规则，最多选择十项，明确报告被忽略项和读取失败。
- `SessionController` 是进程内唯一会话所有者。工作队列执行配对/传输，独立取消队列中断网络；页面通过带 revision 的快照和节流进度事件恢复状态，迟到回调不能恢复已取消会话。

系统分享与应用内内容选择统一经过控制器的输入队列，暂存无需等待当前网络操作。有效的新发送内容会结束旧终态会话，复用正常结束流程清理旧发送项和保留可分享的接收文件；活跃会话、普通唤起和无效输入保留当前结果。

传输不自动重发上传。信任失效由用户确认重新配对，其他失败需核对 PC 结果后明确重发。接收逐项领取并保留已完成项，失败项可显式重试；只有已完成的结果才能用于复制、分享或预览。

暂存文件位于私有 cache；失败、取消中的部分文件立即删除。待发送项移除时清理来源文件；已完成接收项在页面退出后保留供系统分享读取，启动及每小时清理超过 24 小时且没有活跃句柄的目录。不持久化传输历史。

设备测试由 `src/androidTest` 自带 instrumentation runner 执行，命令和证据边界见 [Android 工程说明](../README.md)。系统 chooser UI、相机、DCloud WebView 生命周期和正式应用的冷热启动入口还需完整宿主验收。
