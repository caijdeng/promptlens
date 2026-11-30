"""发验证码邮件。没设置发信邮箱时，验证码只打印在黑窗口里（只适合自己在电脑上试）。"""
import os
import smtplib
import ssl
from email.header import Header
from email.mime.text import MIMEText
from email.utils import formataddr


def configured() -> bool:
    return bool(os.environ.get("SMTP_HOST") and os.environ.get("SMTP_USER") and os.environ.get("SMTP_PASS"))


def send_code(to: str, code: str, purpose: str) -> None:
    what = "注册账号" if purpose == "register" else "重设密码"
    site = os.environ.get("SITE_NAME", "图片转提示词")
    if not configured():
        print(f"[还没设置发信邮箱] 发给 {to} 的验证码（{what}）：{code}", flush=True)
        return

    host = os.environ["SMTP_HOST"]
    port = int(os.environ.get("SMTP_PORT", "465"))
    user = os.environ["SMTP_USER"]
    body = (
        f"你好，\n\n你正在{site}{what}，验证码是：\n\n    {code}\n\n"
        f"10 分钟内有效。不是你本人操作的话，忽略这封邮件就行。\n"
    )
    msg = MIMEText(body, "plain", "utf-8")
    msg["Subject"] = Header(f"【{site}】验证码 {code}", "utf-8")
    msg["From"] = formataddr((str(Header(site, "utf-8")), user))
    msg["To"] = to

    if port == 465:
        with smtplib.SMTP_SSL(host, port, context=ssl.create_default_context(), timeout=20) as s:
            s.login(user, os.environ["SMTP_PASS"])
            s.sendmail(user, [to], msg.as_string())
    else:
        with smtplib.SMTP(host, port, timeout=20) as s:
            s.starttls(context=ssl.create_default_context())
            s.login(user, os.environ["SMTP_PASS"])
            s.sendmail(user, [to], msg.as_string())
