"""管理用户的小工具（在黑窗口里用）。

  python admin.py list                 列出所有用户和剩余次数
  python admin.py add 邮箱 次数         给某人加次数（负数就是减）
  python admin.py show 邮箱             看某人的次数变化和使用记录
  python admin.py codes 张数 次数        做一批充值码，存到 充值码 文件夹
  python admin.py codelist              看所有充值码用了多少
"""
import secrets
import sys
from datetime import datetime
from pathlib import Path

ALPHABET = "ABCDEFGHJKLMNPQRSTUVWXYZ23456789"  # 去掉了容易看错的 0 O 1 I


def new_code() -> str:
    raw = "".join(secrets.choice(ALPHABET) for _ in range(16))
    return "-".join(raw[i:i + 4] for i in range(0, 16, 4))

import app  # noqa: F401  读取设置并建好数据库
import db


def main(argv):
    if len(argv) < 2 or argv[1] not in ("list", "add", "show", "codes", "codelist"):
        print(__doc__)
        return 1
    cmd = argv[1]
    if cmd == "codes":
        if len(argv) < 4:
            print(__doc__)
            return 1
        count, credits = int(argv[2]), int(argv[3])
        if not (1 <= count <= 1000 and 1 <= credits <= 100000):
            print("张数要在 1~1000，次数要在 1~100000")
            return 1
        shown = [new_code() for _ in range(count)]
        batch = datetime.now().strftime("%Y%m%d-%H%M%S")
        db.add_codes([k.replace("-", "") for k in shown], credits, batch)
        folder = Path(app.BASE) / "充值码"
        folder.mkdir(exist_ok=True)
        out = folder / f"{batch}_{count}张_每张{credits}次.txt"
        out.write_text("\n".join(shown) + "\n", encoding="utf-8")
        print(f"做好了 {count} 张，每张 {credits} 次，存在 {out}")
        return 0
    if cmd == "codelist":
        with db.conn() as c:
            rows = c.execute(
                "SELECT batch, credits, COUNT(*) n, COUNT(used_by) used FROM codes GROUP BY batch, credits ORDER BY batch"
            ).fetchall()
        for r in rows:
            print(f"批次 {r['batch']}  每张 {r['credits']} 次  共 {r['n']} 张  已用 {r['used']} 张")
        return 0
    if cmd == "list":
        with db.conn() as c:
            rows = c.execute("SELECT email, credits, created_at FROM users ORDER BY id").fetchall()
        print(f"共 {len(rows)} 个用户")
        for r in rows:
            print(f"{r['email']:<36} 剩 {r['credits']:>4} 次   注册于 {r['created_at']}")
        return 0

    if len(argv) < 3:
        print(__doc__)
        return 1
    u = db.get_user_by_email(argv[2].strip().lower())
    if not u:
        print("没有这个邮箱的用户")
        return 1

    if cmd == "add":
        n = int(argv[3])
        if not db.change_credits(u["id"], n, "管理员调整"):
            print("余额不够减")
            return 1
        print(f"{u['email']} 现在剩 {db.get_user(u['id'])['credits']} 次")
        return 0

    with db.conn() as c:
        logs = c.execute(
            "SELECT at, change, reason FROM credit_log WHERE user_id=? ORDER BY id DESC LIMIT 30", (u["id"],)
        ).fetchall()
    print(f"{u['email']}  剩 {u['credits']} 次  注册于 {u['created_at']}")
    for r in logs:
        print(f"  {r['at']}  {r['change']:+d}  {r['reason']}")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))
