"""把网站打包成一个文件，准备传到服务器。运行：python pack.py
包里有 设置.env（密钥）和用户数据，不要发给别人。"""
import sqlite3
import tarfile
import tempfile
from pathlib import Path

BASE = Path(__file__).resolve().parent
OUT = BASE / "dist" / "imgprompt.tar.gz"
FILES = ["app.py", "db.py", "mailer.py", "admin.py", "prompt.md", "设置.env", "设置.env.example", "static", "deploy"]


def main():
    OUT.parent.mkdir(exist_ok=True)
    with tempfile.TemporaryDirectory() as tmp:
        snap = Path(tmp) / "site.db"
        src = sqlite3.connect(BASE / "data" / "site.db")
        dst = sqlite3.connect(snap)
        src.backup(dst)  # 安全地复制一份数据库，网站开着也没关系
        src.close()
        dst.close()
        with tarfile.open(OUT, "w:gz", format=tarfile.PAX_FORMAT) as t:
            for name in FILES:
                t.add(BASE / name, arcname=f"imgprompt/{name}",
                      filter=lambda i: None if "__pycache__" in i.name else i)
            t.add(snap, arcname="imgprompt/data/site.db")
            t.add(BASE / "data" / "secret.key", arcname="imgprompt/data/secret.key")
    print("打包好了：", OUT, f"（{OUT.stat().st_size // 1024} KB）")


if __name__ == "__main__":
    main()
