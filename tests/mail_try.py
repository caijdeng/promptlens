"""试发一封验证码邮件给自己。运行：python tests/mail_try.py"""
import os
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
import app  # noqa: E402,F401  读取设置
import mailer  # noqa: E402

if not mailer.configured():
    print("还没填好 SMTP_USER 和 SMTP_PASS")
    sys.exit(1)
to = os.environ["SMTP_USER"]
try:
    mailer.send_code(to, "123456", "register")
    print("已发出，请去", to, "收件箱看看")
except Exception as e:
    print("发送失败：", type(e).__name__, e)
    sys.exit(1)
