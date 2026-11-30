"""自测：用假的 AI 接口和假的邮件，检查网站整条流程。运行：python tests/test_app.py"""
import io
import json
import os
import shutil
import sys
import tempfile
import threading
from http.server import BaseHTTPRequestHandler, HTTPServer
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
TMP = Path(tempfile.mkdtemp(prefix="img2prompt_test_"))

seen = {"fail": False}


class FakeAI(BaseHTTPRequestHandler):
    def do_POST(self):
        body = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
        seen["body"] = body
        seen["auth"] = self.headers.get("Authorization")
        if seen["fail"]:
            self.send_response(500)
            self.end_headers()
            self.wfile.write(b'{"error":"secret upstream detail"}')
            return
        answer = {
            "zh": "一张手机自拍照片……", "en": "Smartphone selfie...", "mj": "selfie --ar 3:4",
            "negative": "blurry", "ratio": "3:4", "details": {"主体": "一位年轻女性"},
        }
        content = "```json\n" + json.dumps(answer, ensure_ascii=False) + "\n```"
        out = json.dumps({"choices": [{"message": {"content": content}}], "usage": {"total_tokens": 9}})
        self.send_response(200)
        self.send_header("Content-Type", "application/json")
        self.end_headers()
        self.wfile.write(out.encode())

    def log_message(self, *a):
        pass


srv = HTTPServer(("127.0.0.1", 0), FakeAI)
threading.Thread(target=srv.serve_forever, daemon=True).start()
os.environ.update(
    AI_API_URL=f"http://127.0.0.1:{srv.server_port}/",
    AI_API_KEY="test-key",
    AI_MODEL="test-model",
    DAILY_LIMIT_PER_IP="100",
    FREE_CREDITS="2",
    REG_LIMIT_PER_IP="2",
    DB_PATH=str(TMP / "test.db"),
    SECRET_KEY="test-secret",
    SMTP_HOST="",
)

import app as site  # noqa: E402
import db  # noqa: E402

mails = []
site.mailer.send_code = lambda to, code, purpose: mails.append((to, code, purpose))

png = bytes.fromhex(
    "89504e470d0a1a0a0000000d4948445200000001000000010806000000"
    "1f15c4890000000d49444154789c6360000002000154a24f5d0000000049454e44ae426082"
)
fails = 0


def check(name, cond):
    global fails
    print(("通过 " if cond else "失败 ") + name)
    fails += 0 if cond else 1


def img():
    return {"image": (io.BytesIO(png), "a.png", "image/png")}


def reset_wait():
    with db.conn() as c:
        c.execute("DELETE FROM events WHERE kind='code_email'")


c = site.app.test_client()

# ---- 页面 ----
r = c.get("/")
check("首页能打开", r.status_code == 200 and "图片转提示词" in r.get_data(as_text=True))
check("状态接口显示已设置", c.get("/api/status").json["ready"] is True)
check("密钥不出现在网页里", "test-key" not in r.get_data(as_text=True))

# ---- 没登录 ----
check("没登录不能生成", c.post("/api/prompt", data=img()).status_code == 401)
check("没登录时 me 是空的", c.get("/api/me").json["user"] is None)

# ---- 注册 ----
check("邮箱格式不对会拦下", c.post("/api/send-code", json={"email": "abc", "purpose": "register"}).status_code == 400)
r = c.post("/api/send-code", json={"email": "Tom@Example.com", "purpose": "register"})
check("发注册验证码", r.status_code == 200 and mails[-1][0] == "tom@example.com")
code = mails[-1][1]
check("1 分钟内不能重发", c.post("/api/send-code", json={"email": "tom@example.com", "purpose": "register"}).status_code == 429)
check("密码太短会拦下", c.post("/api/register", json={"email": "tom@example.com", "code": code, "password": "123"}).status_code == 400)
r = c.post("/api/register", json={"email": "tom@example.com", "code": "000000" if code != "000000" else "111111", "password": "password123"})
check("验证码错了会拦下", r.status_code == 400 and "不对" in r.json["error"])
r = c.post("/api/register", json={"email": "tom@example.com", "code": code, "password": "password123"})
check("注册成功并送次数", r.status_code == 200 and r.json["user"]["credits"] == 2)
check("注册完自动登录", c.get("/api/me").json["user"]["email"] == "tom@example.com")
check("验证码用过就作废", c.post("/api/register", json={"email": "x@example.com", "code": code, "password": "password123"}).status_code == 400)
check("同一邮箱不能再注册", c.post("/api/send-code", json={"email": "tom@example.com", "purpose": "register"}).status_code == 400)
check("密码没有明文存", "password123" not in db.get_user_by_email("tom@example.com")["pw_hash"])

# ---- 生成 ----
r = c.post("/api/prompt", data={**img(), "extra": "换成雪景"})
check("生成提示词成功", r.status_code == 200 and r.json["zh"].startswith("一张"))
check("生成后扣 1 次", r.json["credits"] == 1)
check("去掉了代码块包装", r.json["mj"] == "selfie --ar 3:4")
check("AI 密钥放在请求头里", seen["auth"] == "Bearer test-key")
check("额外要求带上了", "换成雪景" in seen["body"]["messages"][1]["content"][1]["text"])

seen["fail"] = True
r = c.post("/api/prompt", data=img())
check("AI 出错时不扣次数", r.status_code == 502 and db.get_user_by_email("tom@example.com")["credits"] == 1)
check("AI 出错细节不给用户看", "secret upstream" not in r.get_data(as_text=True))
seen["fail"] = False

check("拒绝非图片", c.post("/api/prompt", data={"image": (io.BytesIO(b"hi"), "a.txt", "text/plain")}).status_code == 400)
big = {"image": (io.BytesIO(b"\0" * (9 * 1024 * 1024)), "b.png", "image/png")}
check("超过 8MB 会拦下", c.post("/api/prompt", data=big).status_code in (400, 413))

c.post("/api/prompt", data=img())
r = c.post("/api/prompt", data=img())
check("次数用完会拦下", r.status_code == 402 and db.get_user_by_email("tom@example.com")["credits"] == 0)

# ---- 退出、登录 ----
c.post("/api/logout")
check("退出后变成没登录", c.get("/api/me").json["user"] is None)
check("密码错了登录不了", c.post("/api/login", json={"email": "tom@example.com", "password": "wrongpass1"}).status_code == 400)
r = c.post("/api/login", json={"email": "TOM@example.com", "password": "password123"})
check("密码对了能登录", r.status_code == 200 and r.json["user"]["credits"] == 0)

# ---- 忘记密码 ----
reset_wait()
check("没注册的邮箱不能重设", c.post("/api/send-code", json={"email": "no@example.com", "purpose": "reset"}).status_code == 400)
c.post("/api/send-code", json={"email": "tom@example.com", "purpose": "reset"})
code = mails[-1][1]
check("注册验证码不能拿来重设", mails[-1][2] == "reset")
r = c.post("/api/reset-password", json={"email": "tom@example.com", "code": code, "password": "newpass888"})
check("重设密码成功", r.status_code == 200)
c.post("/api/logout")
check("旧密码不能用了", c.post("/api/login", json={"email": "tom@example.com", "password": "password123"}).status_code == 400)
check("新密码能登录", c.post("/api/login", json={"email": "tom@example.com", "password": "newpass888"}).status_code == 200)

# ---- 防刷 ----
c.post("/api/logout")
for i in range(3):
    reset_wait()
    e = f"u{i}@example.com"
    c.post("/api/send-code", json={"email": e, "purpose": "register"})
    r = c.post("/api/register", json={"email": e, "code": mails[-1][1], "password": "password123"})
    c.post("/api/logout")
check("同一网络每天注册数有上限", r.status_code == 429)

reset_wait()
c.post("/api/send-code", json={"email": "guess@example.com", "purpose": "register"})
for _ in range(5):
    c.post("/api/register", json={"email": "guess@example.com", "code": "999999", "password": "password123"})
r = c.post("/api/register", json={"email": "guess@example.com", "code": mails[-1][1], "password": "password123"})
check("验证码猜错 5 次就作废", r.status_code == 400 and "太多" in r.json["error"])

for _ in range(10):
    c.post("/api/login", json={"email": "tom@example.com", "password": "bad-bad-bad"})
r = c.post("/api/login", json={"email": "tom@example.com", "password": "newpass888"})
check("密码输错太多次会暂时锁住", r.status_code == 429)

# ---- 管理工具 ----
import admin  # noqa: E402

admin.main(["admin.py", "add", "tom@example.com", "10"])
check("管理工具能加次数", db.get_user_by_email("tom@example.com")["credits"] == 10)

# ---- 充值码 ----
with db.conn() as cc:
    cc.execute("DELETE FROM events")
admin.main(["admin.py", "codes", "2", "20"])
files = sorted((ROOT / "充值码").glob("*_2张_每张20次.txt"))
codes = files[-1].read_text(encoding="utf-8").split()
check("管理工具能做充值码", len(codes) == 2 and len(codes[0]) == 19)
c.post("/api/login", json={"email": "tom@example.com", "password": "newpass888"})
check("没登录不能充值", site.app.test_client().post("/api/redeem", json={"code": codes[0]}).status_code == 401)
r = c.post("/api/redeem", json={"code": codes[0].lower().replace("-", " ")})
check("充值码能用（不分大小写和横杠）", r.status_code == 200 and r.json["added"] == 20 and r.json["credits"] == 30)
r = c.post("/api/redeem", json={"code": codes[0]})
check("充值码只能用一次", r.status_code == 400 and "用过" in r.json["error"])
check("乱填的充值码没用", c.post("/api/redeem", json={"code": "AAAA-BBBB-CCCC-DDDD"}).status_code == 400)
for _ in range(10):
    c.post("/api/redeem", json={"code": "ZZZZ-ZZZZ-ZZZZ-ZZZZ"})
check("充值码乱试太多次会锁住", c.post("/api/redeem", json={"code": codes[1]}).status_code == 429)
for f in files:
    f.unlink()

# ---- 生图 ----
gen_calls = []


def fake_image(prompt, negative, size):
    gen_calls.append((prompt, negative, size))
    if "失败" in prompt:
        raise RuntimeError("upstream secret boom")
    return png


site.ask_image = fake_image
before = db.get_user_by_email("tom@example.com")["credits"]
r = c.post("/api/generate", json={"prompt": "一只猫", "negative": "blurry", "ratio": "3:4"})
check("生图成功", r.status_code == 200 and r.json["url"].startswith("/api/image/"))
check("生图扣 3 次", r.json["credits"] == before - 3)
check("画幅换成了对应尺寸", gen_calls[-1][2] == "1728*2368")
img_url = r.json["url"]
check("自己能看生成的图", c.get(img_url).status_code == 200)
check("别人看不到这张图", site.app.test_client().get(img_url).status_code == 404)
r = c.post("/api/generate", json={"prompt": "这次会失败", "ratio": "1:1"})
check("生图失败退回次数", r.status_code == 502 and db.get_user_by_email("tom@example.com")["credits"] == before - 3)
check("生图失败细节不给用户看", "secret" not in r.get_data(as_text=True))
check("乱填画幅会拦下", c.post("/api/generate", json={"prompt": "猫", "ratio": "7:3"}).status_code == 400)
check("空提示词会拦下", c.post("/api/generate", json={"prompt": " ", "ratio": "1:1"}).status_code == 400)
admin.main(["admin.py", "add", "tom@example.com", str(-(before - 3) + 2)])
r = c.post("/api/generate", json={"prompt": "一只猫", "ratio": "1:1"})
check("次数不够 3 次不能生图", r.status_code == 402 and db.get_user_by_email("tom@example.com")["credits"] == 2)
check("文件名猜不到", len(img_url.rsplit("/", 1)[1]) >= 20)

print("全部通过" if not fails else f"{fails} 项失败")
shutil.rmtree(TMP, ignore_errors=True)
sys.exit(1 if fails else 0)
