"""Gmail Watcher - 监听特定发件人的邮件,提取字段并持续推送通知。

逻辑:
1. 每隔 poll_interval_seconds 调用 Gmail API,按规则的 from + extra_query 搜索 is:unread 邮件。
2. 对每条命中的邮件,按 extract_fields 抽取字段,组装 title/body。
3. 用配置的 notifier 发送推送(默认 Pushover priority=2,会一直响铃直到用户在 App 里 Acknowledge)。
4. 邮件依然 UNREAD 时,按 repeat_interval_seconds 间隔重复发送(直到 max_repeats 或被读)。
5. 用户在 Gmail 里打开邮件 → UNREAD 标签消失 → 状态从 alerts 里清掉,提醒结束。
"""

from __future__ import annotations

import argparse
import logging
import signal
import sys
import time
from pathlib import Path

from .config import Rule, load_config
from .gmail_client import GmailClient, Message
from .matcher import extract_fields, format_alert
from .notifier import make_notifier, Notifier
from .state import AlertState, State, load_state, now, save_state

log = logging.getLogger("gmail-watcher")


class Watcher:
    def __init__(self, config_path: str):
        self.config = load_config(config_path)
        logging.basicConfig(
            level=getattr(logging, self.config.log_level, logging.INFO),
            format="%(asctime)s [%(levelname)s] %(name)s: %(message)s",
        )
        self.gmail = GmailClient(
            credentials_file=self.config.gmail.credentials_file,
            token_file=self.config.gmail.token_file,
        )
        self.notifier: Notifier = make_notifier(self.config.notifier)
        self.state: State = load_state(self.config.state_file)
        self._stopping = False

    def stop(self, *_: object) -> None:
        log.info("收到停止信号,准备退出…")
        self._stopping = True

    def run(self) -> None:
        signal.signal(signal.SIGINT, self.stop)
        if hasattr(signal, "SIGTERM"):
            signal.signal(signal.SIGTERM, self.stop)
        log.info(
            "启动,共 %d 条规则,轮询间隔 %ds",
            len(self.config.rules),
            self.config.gmail.poll_interval_seconds,
        )
        while not self._stopping:
            try:
                self.tick()
            except Exception:
                log.exception("tick 失败,继续重试")
            self._sleep(self.config.gmail.poll_interval_seconds)
        log.info("已退出")

    def _sleep(self, seconds: int) -> None:
        end = time.monotonic() + seconds
        while not self._stopping and time.monotonic() < end:
            time.sleep(min(1.0, end - time.monotonic()))

    def tick(self) -> None:
        for rule in self.config.rules:
            self._tick_rule(rule)
        self._reap_read_messages()
        save_state(self.state, self.config.state_file)

    def _tick_rule(self, rule: Rule) -> None:
        query = rule.gmail_query()
        log.debug("规则 %s 查询: %s", rule.name, query)
        try:
            ids = self.gmail.search(query, max_results=50)
        except Exception:
            log.exception("规则 %s Gmail 搜索失败", rule.name)
            return
        for mid in ids:
            try:
                self._handle_message(rule, mid)
            except Exception:
                log.exception("处理邮件 %s 失败", mid)

    def _handle_message(self, rule: Rule, message_id: str) -> None:
        existing = self.state.alerts.get(message_id)
        ts = now()
        if existing is None:
            message = self.gmail.get_message(message_id)
            if not message.is_unread:
                return
            self._send(rule, message)
            self.state.alerts[message_id] = AlertState(
                message_id=message_id,
                rule_name=rule.name,
                first_alerted_at=ts,
                last_alerted_at=ts,
                repeat_count=1,
            )
            return

        # already alerted at least once — decide whether to repeat
        if rule.max_repeats and existing.repeat_count >= rule.max_repeats:
            log.info("邮件 %s 已达到最大重复次数 %d,停止提醒", message_id, rule.max_repeats)
            return
        if ts - existing.last_alerted_at < rule.repeat_interval_seconds:
            return
        if not self.gmail.is_unread(message_id):
            log.info("邮件 %s 已被阅读,清除提醒", message_id)
            self.state.alerts.pop(message_id, None)
            return
        message = self.gmail.get_message(message_id)
        self._send(rule, message)
        existing.last_alerted_at = ts
        existing.repeat_count += 1

    def _send(self, rule: Rule, message: Message) -> None:
        fields = extract_fields(rule, message)
        title, body = format_alert(rule, message, fields)
        log.info("推送 [%s] msg=%s subject=%s fields=%s", rule.name, message.id, message.subject, fields)
        self.notifier.send(title=title, body=body, url=message.web_url)

    def _reap_read_messages(self) -> None:
        """Drop alerts for messages the user already opened in Gmail."""
        to_remove: list[str] = []
        for mid in list(self.state.alerts.keys()):
            try:
                if not self.gmail.is_unread(mid):
                    to_remove.append(mid)
            except Exception:
                log.exception("检查邮件 %s 状态失败", mid)
        for mid in to_remove:
            log.info("邮件 %s 已读,移除活跃提醒", mid)
            self.state.alerts.pop(mid, None)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Gmail Watcher")
    parser.add_argument(
        "-c",
        "--config",
        default="config.yaml",
        help="配置文件路径 (默认: config.yaml)",
    )
    args = parser.parse_args(argv)
    if not Path(args.config).exists():
        print(
            f"找不到配置文件 {args.config}。请复制 config.example.yaml 为 config.yaml 并填写。",
            file=sys.stderr,
        )
        return 2
    Watcher(args.config).run()
    return 0


if __name__ == "__main__":
    sys.exit(main())
