"""Provider-agnostic SMTP for magic links (any SMTP relay: Mailgun, Postmark,
SES, Brevo, your own server). Configured entirely from .env."""
from __future__ import annotations

import asyncio
import logging
import smtplib
import ssl
from email.message import EmailMessage
from email.utils import formatdate, make_msgid

import config

log = logging.getLogger("mailer")


def _send(msg: EmailMessage) -> None:
    ctx = ssl.create_default_context()
    if config.SMTP_SECURITY == "ssl":
        s = smtplib.SMTP_SSL(config.SMTP_HOST, config.SMTP_PORT, timeout=15, context=ctx)
    else:
        s = smtplib.SMTP(config.SMTP_HOST, config.SMTP_PORT, timeout=15)
    with s:
        if config.SMTP_SECURITY == "starttls":
            s.starttls(context=ctx)
        if config.SMTP_USER:
            s.login(config.SMTP_USER, config.SMTP_PASSWORD)
        s.send_message(msg)


async def send_magic_link(to: str, link: str) -> None:
    msg = EmailMessage()
    msg["From"] = config.SMTP_FROM
    msg["To"] = to
    msg["Subject"] = "Your CachAI sign-in link"
    msg["Date"] = formatdate(localtime=False)
    msg["Message-ID"] = make_msgid(domain=config.SMTP_FROM.rsplit("@", 1)[-1].strip(">"))
    msg.set_content(
        "Hi,\n\n"
        "use this link to sign in to CachAI. It works once and expires in "
        f"{config.MAGIC_LINK_TTL_MIN} minutes:\n\n{link}\n\n"
        "If you didn't ask for it, ignore this email; nothing happens without a click.\n\n"
        "- CachAI\n", cte="7bit")
    try:
        await asyncio.to_thread(_send, msg)
        log.info("magic link sent")
    except Exception as e:  # never log the address or the link
        log.error("magic link delivery failed: %s", type(e).__name__)
