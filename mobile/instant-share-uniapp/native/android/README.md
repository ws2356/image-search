<!--
Purpose: Describe independently verifiable Android protocol code and its native integration boundary.
Author: GPT-6 (Codex)
Created: 2026-12-05
-->
# Android 原生模块

`security` 是可在 JVM 测试、可供 Android 26+ 使用的 Java 8 协议模块。当前实现原始 X25519 公钥交换、HKDF-SHA256、PIN / QR opt 配对认证、AES-256-GCM、Base64URL、P-256 证书与 DER 会话签名，以及单个对端的 TLS 公钥固定；不依赖 Vue 或 DCloud，不向网页暴露密钥。X25519 / HKDF 和证书编码使用固定版本的 Bouncy Castle，AES / HMAC / 签名使用系统 JCA，不注册或替换系统密码提供者。

```bash
./gradlew :security:test :protocol:test
```

需要 Java 17+ 运行 Gradle；生成的代码以 Java 8 为基线。首次执行下载 Gradle 和 Maven 固定依赖，依赖校验值位于 `gradle/verification-metadata.xml`。测试需要仓库根目录 `.venv/bin/python` 可以导入现有 PC 依赖；可用 `SNAPGET_PC_PYTHON` 指定其他已配置的 Python。

测试先调用仓库中未改动的 PC `security.py` / `trust_crypto.py` 生成向量，再验证 Java 的公钥、共享密钥、会话密钥、配对认证及信封字节；另有 RFC 7748 固定向量及错误长度、非法公钥、篡改标签检查。生成文件保存在被忽略的 `security/build/`，不修改 PC 信任库或身份。

`DeviceCertificate` 接受平台拥有的 P-256 密钥对，不负责存储或导出私钥；证书保留设备 UUID OID `2.25.37020860436019521` 和 DER UTF8String 编码。测试由真实 PC 读取生成的证书、验证 `ecdsa-sha256` 会话签名，并确认修改会话 ID 后验证失败；只替换 PC 的证书存储读取边界，测试不写入用户的信任库。

`PinnedPeer` 从已确认的 PC 证书构造，先绑定设备 ID，再对当前连接固定公钥；同时检查有效期。它只配置传入连接的 TLS 和主机认证，不修改全局默认设置、不接受其他公钥、不跟随重定向，也不发送 TLS 客户端证书。真实本地 HTTPS 测试使用 PC 生成的自签证书，验证匹配公钥成功、错误公钥失败，以及相同公钥重新签发的证书可接受。

这是原生能力的一部分。DCloud Module 适配、Android Keystore 持久身份、业务网络和系统入口仍需继续接入，尚未生成包含这些能力的 APK，也不能以 JVM 测试替代设备验收。离线 SDK 要匹配资源编译器版本；目前资源命令实际报告 `5.27 (vue3)`，本机 HBuilderX 安装版本为 5.34，不能据此宣称两者已匹配。

## HTTP 配对

`protocol/TrustSessionClient` 在原生工作线程同步执行一次配对，持有并在结束时擦除临时密钥。握手支持地址回退，PIN 请求与确认使用经过认证的信封，确认结果绑定预期 PC 的设备 ID；原始 HTTP 错误码保留在 `ProtocolException` 中。错误 PIN 可由用户显式重试；确认请求不会自动重发。所有请求有超时、响应大小限制并禁止重定向；`close()` 标记会话结束、断开当前 I/O，后续请求立即失败。

集成测试会启动现有 PC `InstantShareHTTPServer`，使用真实路由、会话注册表、密钥派生、配对认证和加密逻辑，仅替换身份与信任证书存储边界。覆盖首次 PIN 配对、错误 PIN 后重试、扫码 opt 确认、多地址回退、错误设备 ID 和关闭后拒绝请求；另用不回复的本地服务验证等待中的 HTTP 请求能被取消。这个流程尚未接入 uni-app 主应用，也不代表 PC/手机真实局域网联调已通过。
