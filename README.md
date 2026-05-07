# Gmail Watcher

监听 Gmail 中特定发件人的来信,从邮件内容里抽取你关心的字段,然后给手机发推送 — **一直重复推送直到你看到为止**。

## 工作原理

1. 程序按你配置的间隔轮询 Gmail (`is:unread` + `from:` 过滤)。
2. 命中的邮件 → 用正则抽取字段 (订单号、金额…等) → 组装提醒。
3. 调用推送服务发送。
4. 只要这封邮件在 Gmail 里还是未读状态,就按 `repeat_interval_seconds` 反复重发,直到:
   - 你在 Gmail 里打开/标记已读(最常用),或
   - 触达 `max_repeats` 上限,或
   - 推送服务自身的"紧急确认"机制被你点掉(如 Pushover priority=2)。

## 推送服务选择

| 服务 | 是否真正"响到看到为止" | 备注 |
| --- | --- | --- |
| **Pushover** (推荐) | ✅ 原生 priority=2 紧急消息,会在 App 里反复响铃直到你点 Acknowledge | 一次性买断,iOS/Android 都有 |
| **Telegram** | ⚠️ 没有原生 ack,靠脚本按 `repeat_interval_seconds` 重发,直到 Gmail 标已读 | 免费,稳定 |
| **Bark** | ⚠️ iOS only;通过 critical level 强提醒,但每条只响一次,靠脚本 repeat 来"持续提醒" | 免费,可自建服务器,国内体验好 |
| **console** | 调试用,只打日志 | — |

### Telegram 设置

1. 在 Telegram 搜 `@BotFather` → `/newbot` → 起名 → 拿到 `bot_token` (形如 `123456:ABCDEF...`)。
2. 在 Telegram 里跟你的 bot 发任意一条消息(必须先发,bot 才能给你回)。
3. 浏览器打开 `https://api.telegram.org/bot<bot_token>/getUpdates`,在返回的 JSON 里找 `chat.id`,那串数字就是你的 `chat_id`。
4. 把 `bot_token` 和 `chat_id` 填到 `config.yaml`。

## 安装

```bash
python -m venv .venv
. .venv/bin/activate     # Windows: .venv\Scripts\activate
pip install -r requirements.txt
```

## Gmail OAuth 凭据

1. 打开 [Google Cloud Console](https://console.cloud.google.com/) → 创建项目。
2. 启用 **Gmail API**。
3. 配置 OAuth 同意屏幕(External / Testing 即可,把自己邮箱加到测试用户)。
4. **凭据** → 创建 OAuth 客户端 → 应用类型选 **桌面**。
5. 下载 JSON,重命名为 `credentials.json` 放到本项目根目录。
6. 第一次运行会弹浏览器授权,授权后自动生成 `token.json`,后续不再需要交互。

> 仅请求 `gmail.readonly` 权限。

## 配置

```bash
cp config.example.yaml config.yaml
# 编辑 config.yaml,填入:
#   - rules.senders: 你想监听的发件人(支持多个)
#   - rules.extract_fields: 想抽取的字段(命名捕获组)
#   - notifier.provider: pushover / bark / console
#   - 对应 provider 下的 user_key / device_key 等密钥
```

## 运行

```bash
python -m src.main -c config.yaml
```

进程会一直跑。建议:

- **Linux/macOS**: systemd / launchd / `nohup`
- **Windows**: 计划任务,或用 `pythonw` 后台运行
- **服务器**: Docker / pm2 / supervisor 都可以

## 文件说明

```
src/
  main.py          ← 主循环、信号处理
  config.py        ← 解析 config.yaml
  gmail_client.py  ← Gmail API 封装(列消息、读消息、判断 UNREAD)
  matcher.py       ← 字段抽取 + 提醒文案组装
  notifier.py      ← Pushover / Bark / console 适配
  state.py         ← 提醒状态持久化(谁还在响、响了几次)
config.example.yaml
requirements.txt
.gitignore         ← 已忽略 config.yaml / credentials.json / token.json / state.json
```

## 安全提醒

- `config.yaml` / `credentials.json` / `token.json` **不要**提交到 git,`.gitignore` 已经处理。
- Pushover/Bark 的密钥就是 webhook,泄露会被滥用。
