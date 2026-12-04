<!--
Purpose: Describe independently verifiable Android protocol code and its native integration boundary.
Author: GPT-6 (Codex)
Created: 2026-12-05
-->
# Android 原生模块

`security` 是可在 JVM 测试、可供 Android 26+ 使用的 Java 8 协议模块。当前实现原始 X25519 公钥交换、HKDF-SHA256、PIN / QR opt 配对认证、AES-256-GCM 和 Base64URL；不依赖 Vue 或 DCloud，不向网页暴露密钥。X25519 / HKDF 使用固定版本的 Bouncy Castle 轻量 API，AES / HMAC 使用系统 JCA，不注册或替换系统密码提供者。

```bash
./gradlew :security:test
```

需要 Java 17+ 运行 Gradle；生成的代码以 Java 8 为基线。首次执行下载 Gradle 和 Maven 固定依赖，依赖校验值位于 `gradle/verification-metadata.xml`。测试需要仓库根目录 `.venv/bin/python` 可以导入现有 PC 依赖；可用 `SNAPGET_PC_PYTHON` 指定其他已配置的 Python。

测试先调用仓库中未改动的 PC `security.py` / `trust_crypto.py` 生成向量，再验证 Java 的公钥、共享密钥、会话密钥、配对认证及信封字节；另有 RFC 7748 固定向量及错误长度、非法公钥、篡改标签检查。生成文件保存在被忽略的 `security/build/`，不修改 PC 信任库或身份。

这是原生能力的一部分。DCloud Module 适配、Android Keystore 持久身份、TLS 固定公钥、网络和系统入口仍需继续接入，尚未生成包含这些能力的 APK，也不能以 JVM 测试替代设备验收。离线 SDK 要匹配资源编译器版本；目前资源命令实际报告 `5.27 (vue3)`，本机 HBuilderX 安装版本为 5.34，不能据此宣称两者已匹配。
