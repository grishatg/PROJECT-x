"""Pluggable alert delivery: console, desktop notification, optional email.

Each channel fails soft: a broken channel logs and is skipped, never crashing the
alert run. Email is only active when SMTP_* is fully configured in .env AND enabled
in config.yaml.
"""
from __future__ import annotations

import smtplib
from email.message import EmailMessage

from ..config import Settings
from .rules import Alert


class ConsoleChannel:
    name = "console"

    def send(self, alert: Alert) -> bool:
        icon = "⚠️ " if alert.severity == "warning" else "🔔 "
        print(f"{icon}[{alert.kind}] {alert.message}")
        return True


class DesktopChannel:
    name = "desktop"

    def send(self, alert: Alert) -> bool:
        try:
            from plyer import notification
            notification.notify(title=f"RevDash: {alert.kind}",
                                message=alert.message, timeout=8)
            return True
        except Exception:
            return False


class EmailChannel:
    name = "email"

    def __init__(self, settings: Settings):
        self.s = settings.secrets

    def send(self, alert: Alert) -> bool:
        if not self.s.email_configured:
            return False
        try:
            msg = EmailMessage()
            msg["Subject"] = f"RevDash alert: {alert.kind} {alert.symbol}".strip()
            msg["From"] = self.s.smtp_from
            msg["To"] = self.s.alert_email_to
            msg.set_content(alert.message + "\n\n— RevDash (informational only, "
                            "not financial advice)")
            with smtplib.SMTP(self.s.smtp_host, self.s.smtp_port, timeout=15) as srv:
                srv.starttls()
                srv.login(self.s.smtp_user, self.s.smtp_password)
                srv.send_message(msg)
            return True
        except Exception:
            return False


def build_channels(settings: Settings) -> list:
    d = settings.alerts.get("delivery", {}) or {}
    channels = []
    if d.get("console", True):
        channels.append(ConsoleChannel())
    if d.get("desktop", True):
        channels.append(DesktopChannel())
    if d.get("email", False):
        channels.append(EmailChannel(settings))
    return channels
