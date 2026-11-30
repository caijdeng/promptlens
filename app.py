"""图片转提示词网站。

第一步：上传图片，用阿里百炼或豆包看图，生成提示词。
第二步：邮箱注册登录，新用户送积分，每次生成扣 1 分。

启动：双击 启动.bat，或运行 python start.py，然后浏览器打开 http://127.0.0.1:5000
设置：把 设置.env.example 复制成 设置.env，填入 API 密钥和模型名。
"""
import base64
import hashlib
import hmac
import json
import os
import re
import secrets
import time
import urllib.error
import urllib.request
from datetime import timedelta
from pathlib import Path

from flask import Flask, jsonify, request, send_from_directory, session
from werkzeug.security import check_password_hash, generate_password_hash

BASE = Path(__file__).resolve().parent


def load_env(path: Path) -> None:
    """读取 设置.env 里的 KEY=VALUE，已存在的系统环境变量优先。"""
    if not path.exists():
        return
    for line in path.read_text(encoding="utf-8").splitlines():
        line = line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        k, v = line.split("=", 1)
        os.environ.setdefault(k.strip(), v.strip().strip('"').strip("'"))


load_env(BASE / "设置.env")

import db  # noqa: E402  (要在读完设置之后再导入，DB_PATH 才生效)
import mailer  # noqa: E402

PROVIDERS = {
    "doubao": "https://ark.cn-beijing.volces.com/api/v3/chat/completions",
    "bailian": "https://dashscope.aliyuncs.com/compatible-mode/v1/chat/completions",
}
PROVIDER = os.environ.get("AI_PROVIDER", "doubao").strip().lower()
API_KEY = os.environ.get("AI_API_KEY") or os.environ.get("ARK_API_KEY", "")
MODEL = os.environ.get("AI_MODEL") or os.environ.get("ARK_MODEL", "")
API_URL = (
    os.environ.get("AI_API_URL")
    or os.environ.get("ARK_API_URL")
    or PROVIDERS.get(PROVIDER, PROVIDERS["doubao"])
)
IMAGE_MODEL = os.environ.get("IMAGE_MODEL", "qwen-image-2.0" if PROVIDER == "bailian" else "")
IMAGE_API_URL = os.environ.get(
    "IMAGE_API_URL", "https://dashscope.aliyuncs.com/api/v1/services/aigc/multimodal-generation/generation"
)
IMAGE_COST = int(os.environ.get("IMAGE_COST", "3"))
IMAGE_DAILY_LIMIT = int(os.environ.get("IMAGE_DAILY_LIMIT_PER_IP", "30"))
SIZES = {  # 画幅 -> 千问生图推荐分辨率
    "1:1": "2048*2048", "16:9": "2688*1536", "9:16": "1536*2688",
    "4:3": "2368*1728", "3:4": "1728*2368",
}
DAILY_LIMIT = int(os.environ.get("DAILY_LIMIT_PER_IP", "30"))
FREE_CREDITS = int(os.environ.get("FREE_CREDITS", "5"))
REG_LIMIT_PER_IP = int(os.environ.get("REG_LIMIT_PER_IP", "3"))
HOST = os.environ.get("HOST", "127.0.0.1")
PORT = int(os.environ.get("PORT", "5000"))
MAX_BYTES = 8 * 1024 * 1024  # 单张图最大 8MB
ALLOWED_TYPES = {"image/jpeg", "image/png", "image/webp", "image/gif", "image/bmp"}

CODE_TTL = 10 * 60        # 验证码 10 分钟有效
CODE_RESEND_WAIT = 60     # 同一邮箱 60 秒内只能发一次
CODE_MAX_TRIES = 5        # 一个验证码最多猜 5 次
CODES_PER_IP_DAY = 10     # 每个网络地址每天最多发 10 封
LOGIN_FAILS_LIMIT = 10    # 每个网络地址 15 分钟内最多输错 10 次密码
PW_MIN = 8

EMAIL_RE = re.compile(r"^[A-Za-z0-9._%+\-]+@[A-Za-z0-9.\-]+\.[A-Za-z]{2,}$")
SYSTEM_PROMPT = (BASE / "prompt.md").read_text(encoding="utf-8")


def load_secret() -> str:
    """登录状态要用的密钥。没设置就自动生成一个存在 data/secret.key。"""
    if os.environ.get("SECRET_KEY"):
        return os.environ["SECRET_KEY"]
    p = db.db_path().parent / "secret.key"
    p.parent.mkdir(parents=True, exist_ok=True)
    if not p.exists():
        p.write_text(secrets.token_hex(32), encoding="utf-8")
    return p.read_text(encoding="utf-8").strip()


db.init()
app = Flask(__name__, static_folder=None)
app.config.update(
    MAX_CONTENT_LENGTH=MAX_BYTES + 1024 * 1024,
    SECRET_KEY=load_secret(),
    SESSION_COOKIE_HTTPONLY=True,
    SESSION_COOKIE_SAMESITE="Lax",
    PERMANENT_SESSION_LIFETIME=timedelta(days=30),
    SESSION_COOKIE_SECURE=os.environ.get("COOKIE_SECURE") == "1",  # 上线用 https 时打开
)
if os.environ.get("BEHIND_PROXY") == "1":
    # 上线时前面有 Caddy 转发，要从转发头里拿到用户真实的网络地址，防刷才准
    from werkzeug.middleware.proxy_fix import ProxyFix

    app.wsgi_app = ProxyFix(app.wsgi_app, x_for=1, x_proto=1, x_host=1)


def client_ip() -> str:
    return request.remote_addr or "unknown"


def err(msg: str, code: int = 400):
    return jsonify(error=msg), code


def body() -> dict:
    return request.get_json(silent=True) or request.form.to_dict()


def clean_email(s) -> str:
    return str(s or "").strip().lower()


def code_hash(email: str, purpose: str, code: str) -> str:
    key = app.config["SECRET_KEY"].encode()
    return hmac.new(key, f"{email}|{purpose}|{code}".encode(), hashlib.sha256).hexdigest()


def current_user():
    uid = session.get("uid")
    return db.get_user(uid) if uid else None


def login_as(uid: int) -> None:
    session.clear()
    session.permanent = True
    session["uid"] = uid


# ---------------- 页面 ----------------

@app.get("/")
def index():
    return send_from_directory(BASE / "static", "index.html")


@app.get("/static/<path:name>")
def static_files(name):
    return send_from_directory(BASE / "static", name)


@app.get("/api/status")
def status():
    return jsonify(
        ready=bool(API_KEY and MODEL),
        daily_limit=DAILY_LIMIT,
        free_credits=FREE_CREDITS,
        mail_ready=mailer.configured(),
        image_ready=bool(API_KEY and IMAGE_MODEL),
        image_cost=IMAGE_COST,
        ratios=list(SIZES),
    )


# ---------------- 账号 ----------------

@app.get("/api/me")
def me():
    u = current_user()
    if not u:
        return jsonify(user=None)
    return jsonify(user={"email": u["email"], "credits": u["credits"]})


@app.post("/api/send-code")
def send_code():
    d = body()
    email = clean_email(d.get("email"))
    purpose = d.get("purpose")
    if purpose not in ("register", "reset"):
        return err("用途不对")
    if not EMAIL_RE.match(email) or len(email) > 254:
        return err("邮箱格式不对")
    exists = db.get_user_by_email(email) is not None
    if purpose == "register" and exists:
        return err("这个邮箱已经注册过了，请直接登录")
    if purpose == "reset" and not exists:
        return err("这个邮箱还没注册")
    if db.count_events("code_email", email, CODE_RESEND_WAIT):
        return err("发得太快了，请 1 分钟后再试", 429)
    if db.count_events("code_ip", client_ip(), 86400) >= CODES_PER_IP_DAY:
        return err("今天发验证码的次数太多了，明天再试", 429)

    code = f"{secrets.randbelow(1_000_000):06d}"
    try:
        mailer.send_code(email, code, purpose)
    except Exception as e:
        app.logger.warning("发邮件失败: %s", e)
        return err("验证码邮件没发出去，请稍后再试", 502)
    db.save_code(email, purpose, code_hash(email, purpose, code), CODE_TTL)
    db.add_event("code_email", email)
    db.add_event("code_ip", client_ip())
    tip = "验证码已发到你的邮箱，10 分钟内有效"
    if not mailer.configured():
        tip = "还没设置发信邮箱，验证码显示在网站的黑窗口里"
    return jsonify(ok=True, message=tip)


def verify_code(email: str, purpose: str, code: str):
    result = db.check_code(email, purpose, code_hash(email, purpose, code.strip()), CODE_MAX_TRIES)
    return {
        "ok": None,
        "none": "请先获取验证码",
        "expired": "验证码过期了，请重新获取",
        "wrong": "验证码不对",
        "too_many": "验证码输错太多次，请重新获取",
    }[result]


@app.post("/api/register")
def register():
    d = body()
    email = clean_email(d.get("email"))
    password = str(d.get("password") or "")
    if not EMAIL_RE.match(email):
        return err("邮箱格式不对")
    if len(password) < PW_MIN:
        return err(f"密码至少 {PW_MIN} 位")
    if db.get_user_by_email(email):
        return err("这个邮箱已经注册过了，请直接登录")
    problem = verify_code(email, "register", str(d.get("code") or ""))
    if problem:
        return err(problem)
    if db.count_events("register_ip", client_ip(), 86400) >= REG_LIMIT_PER_IP:
        return err("这个网络今天注册的账号太多了，明天再试", 429)
    uid = db.create_user(email, generate_password_hash(password), FREE_CREDITS, client_ip())
    db.add_event("register_ip", client_ip())
    login_as(uid)
    return jsonify(user={"email": email, "credits": FREE_CREDITS})


@app.post("/api/login")
def login():
    d = body()
    email = clean_email(d.get("email"))
    password = str(d.get("password") or "")
    if db.count_events("login_fail", client_ip(), 900) >= LOGIN_FAILS_LIMIT:
        return err("密码输错太多次了，请 15 分钟后再试", 429)
    u = db.get_user_by_email(email)
    if not u or not check_password_hash(u["pw_hash"], password):
        db.add_event("login_fail", client_ip())
        return err("邮箱或密码不对")
    login_as(u["id"])
    return jsonify(user={"email": u["email"], "credits": u["credits"]})


@app.post("/api/logout")
def logout():
    session.clear()
    return jsonify(ok=True)


@app.post("/api/reset-password")
def reset_password():
    d = body()
    email = clean_email(d.get("email"))
    password = str(d.get("password") or "")
    if len(password) < PW_MIN:
        return err(f"密码至少 {PW_MIN} 位")
    u = db.get_user_by_email(email)
    if not u:
        return err("这个邮箱还没注册")
    problem = verify_code(email, "reset", str(d.get("code") or ""))
    if problem:
        return err(problem)
    db.set_password(email, generate_password_hash(password))
    login_as(u["id"])
    return jsonify(user={"email": u["email"], "credits": u["credits"]})


# ---------------- 生成提示词 ----------------

def extract_json(text: str) -> dict:
    """模型偶尔会带上代码块或多余的话，取出第一个完整的 JSON 对象。"""
    text = text.strip()
    text = re.sub(r"^```(?:json)?\s*|\s*```$", "", text)
    try:
        return json.loads(text)
    except json.JSONDecodeError:
        pass
    start = text.find("{")
    end = text.rfind("}")
    if start != -1 and end > start:
        return json.loads(text[start : end + 1])
    raise ValueError("模型没有按格式返回")


def ask_ai(image_bytes: bytes, mime: str, extra: str) -> dict:
    data_url = f"data:{mime};base64," + base64.b64encode(image_bytes).decode()
    user_text = "请分析这张图片并按要求输出 JSON。"
    if extra:
        user_text += f"\n用户的额外要求：{extra[:200]}"
    payload_in = {
        "model": MODEL,
        "messages": [
            {"role": "system", "content": SYSTEM_PROMPT},
            {
                "role": "user",
                "content": [
                    {"type": "image_url", "image_url": {"url": data_url}},
                    {"type": "text", "text": user_text},
                ],
            },
        ],
        "temperature": 0.3,
        "max_tokens": 2000,
    }
    req = urllib.request.Request(
        API_URL,
        data=json.dumps(payload_in).encode("utf-8"),
        headers={"Content-Type": "application/json", "Authorization": f"Bearer {API_KEY}"},
        method="POST",
    )
    try:
        with urllib.request.urlopen(req, timeout=120) as resp:
            payload = json.loads(resp.read().decode("utf-8"))
    except urllib.error.HTTPError as e:
        detail = e.read().decode("utf-8", "ignore")[:500]
        raise RuntimeError(f"AI 接口报错 {e.code}：{detail}") from None
    except urllib.error.URLError as e:
        raise RuntimeError(f"连不上 AI 接口：{e.reason}") from None

    content = payload["choices"][0]["message"]["content"]
    result = extract_json(content)
    result["usage"] = payload.get("usage", {})
    return result


@app.post("/api/prompt")
def make_prompt():
    if not (API_KEY and MODEL):
        return err("还没设置 AI 密钥或模型名，请先填好 设置.env", 503)
    u = current_user()
    if not u:
        return err("请先登录", 401)

    f = request.files.get("image")
    if not f:
        return err("没有收到图片")
    mime = (f.mimetype or "").lower()
    if mime not in ALLOWED_TYPES:
        return err("只支持 jpg、png、webp、gif、bmp 图片")
    data = f.read(MAX_BYTES + 1)
    if len(data) > MAX_BYTES:
        return err("图片太大，请小于 8MB")
    if not data:
        return err("图片是空的")

    if db.count_events("prompt_ip", client_ip(), 86400) >= DAILY_LIMIT:
        return err(f"这个网络今天用的次数太多了（每天 {DAILY_LIMIT} 次）", 429)
    if not db.change_credits(u["id"], -1, "生成提示词"):
        return err("次数用完了，请充值", 402)
    db.add_event("prompt_ip", client_ip())

    extra = (request.form.get("extra") or "").strip()
    t0 = time.time()
    user_msg = "生成失败，次数已退回，请稍后再试"
    try:
        result = ask_ai(data, mime, extra)
        if result.get("error"):
            user_msg = str(result["error"])[:100] + "（次数已退回）"
            raise RuntimeError(user_msg)
    except Exception as e:  # 失败退回积分；接口细节只写进黑窗口，不给用户看
        db.change_credits(u["id"], 1, "生成失败退回")
        db.log_usage(u["id"], False, None, round(time.time() - t0, 1))
        app.logger.warning("生成失败: %s", e)
        return err(user_msg, 502)

    seconds = round(time.time() - t0, 1)
    db.log_usage(u["id"], True, result.get("usage", {}).get("total_tokens"), seconds)
    result.pop("usage", None)
    result["seconds"] = seconds
    result["credits"] = db.get_user(u["id"])["credits"]
    return jsonify(result)


# ---------------- 充值码 ----------------

CODE_RE = re.compile(r"[^A-Z0-9]")


@app.post("/api/redeem")
def redeem():
    u = current_user()
    if not u:
        return err("请先登录", 401)
    if db.count_events("redeem_fail", f"u{u['id']}", 3600) >= 10 or \
            db.count_events("redeem_fail", client_ip(), 3600) >= 20:
        return err("充值码输错太多次了，请 1 小时后再试", 429)
    code = CODE_RE.sub("", str(body().get("code") or "").upper())
    added = db.redeem_code(code, u["id"]) if code else None
    if not added:
        db.add_event("redeem_fail", f"u{u['id']}")
        db.add_event("redeem_fail", client_ip())
        return err("这个充值码已经用过了" if added == 0 else "充值码不对")
    credits = db.get_user(u["id"])["credits"]
    return jsonify(added=added, credits=credits)


# ---------------- 生图 ----------------

IMG_DIR = db.db_path().parent / "images"


def ask_image(prompt: str, negative: str, size: str) -> bytes:
    payload_in = {
        "model": IMAGE_MODEL,
        "input": {"messages": [{"role": "user", "content": [{"text": prompt}]}]},
        "parameters": {
            "negative_prompt": negative[:500],
            "size": size,
            "n": 1,
            "prompt_extend": False,
            "watermark": False,
        },
    }
    req = urllib.request.Request(
        IMAGE_API_URL,
        data=json.dumps(payload_in).encode("utf-8"),
        headers={"Content-Type": "application/json", "Authorization": f"Bearer {API_KEY}"},
        method="POST",
    )
    try:
        with urllib.request.urlopen(req, timeout=180) as resp:
            payload = json.loads(resp.read().decode("utf-8"))
    except urllib.error.HTTPError as e:
        detail = e.read().decode("utf-8", "ignore")[:500]
        raise RuntimeError(f"生图接口报错 {e.code}：{detail}") from None
    except urllib.error.URLError as e:
        raise RuntimeError(f"连不上生图接口：{e.reason}") from None
    try:
        url = payload["output"]["choices"][0]["message"]["content"][0]["image"]
    except (KeyError, IndexError, TypeError):
        raise RuntimeError(f"生图接口没返回图片：{str(payload)[:300]}") from None
    if not str(url).startswith("https://"):
        raise RuntimeError("生图接口返回的地址不对")
    with urllib.request.urlopen(url, timeout=120) as r:  # 图片链接只保留 24 小时，马上存下来
        data = r.read(30 * 1024 * 1024)
    if not data.startswith(b"\x89PNG") and not data.startswith(b"\xff\xd8"):
        raise RuntimeError("下载到的不是图片")
    return data


@app.post("/api/generate")
def generate():
    if not (API_KEY and IMAGE_MODEL):
        return err("网站还没开通生图", 503)
    u = current_user()
    if not u:
        return err("请先登录", 401)
    d = body()
    prompt = str(d.get("prompt") or "").strip()
    negative = str(d.get("negative") or "").strip()
    ratio = str(d.get("ratio") or "1:1")
    if not prompt:
        return err("提示词是空的")
    if len(prompt) > 2000:
        return err("提示词太长了，请少于 2000 字")
    size = SIZES.get(ratio)
    if not size:
        return err("画幅不对")
    if db.count_events("image_ip", client_ip(), 86400) >= IMAGE_DAILY_LIMIT:
        return err(f"这个网络今天生图的次数太多了（每天 {IMAGE_DAILY_LIMIT} 张）", 429)
    if not db.change_credits(u["id"], -IMAGE_COST, "生图"):
        return err(f"次数不够，生图要 {IMAGE_COST} 次，请先充值", 402)
    db.add_event("image_ip", client_ip())

    t0 = time.time()
    try:
        data = ask_image(prompt, negative, size)
    except Exception as e:  # 失败退回；细节只写进黑窗口
        db.change_credits(u["id"], IMAGE_COST, "生图失败退回")
        app.logger.warning("生图失败: %s", e)
        msg = "这段提示词不能生图，请改一改（次数已退回）" if "DataInspection" in str(e) or "inappropriate" in str(e) \
            else "生图失败，次数已退回，请稍后再试"
        return err(msg, 502)

    ext = "png" if data.startswith(b"\x89PNG") else "jpg"
    name = f"{secrets.token_urlsafe(16)}.{ext}"
    IMG_DIR.mkdir(parents=True, exist_ok=True)
    (IMG_DIR / name).write_bytes(data)
    db.add_image(u["id"], name, prompt, size)
    return jsonify(
        url=f"/api/image/{name}",
        seconds=round(time.time() - t0, 1),
        credits=db.get_user(u["id"])["credits"],
    )


@app.get("/api/image/<name>")
def image_file(name):
    u = current_user()
    if not u or db.image_owner(name) != u["id"]:
        return err("找不到这张图", 404)
    return send_from_directory(IMG_DIR, name, as_attachment=request.args.get("download") == "1")


@app.errorhandler(413)
def too_large(_):
    return err("图片太大，请小于 8MB", 413)


if __name__ == "__main__":
    if not (API_KEY and MODEL):
        print("提示：还没填 设置.env 里的 AI_API_KEY 和 AI_MODEL，网页能打开但不能生成。")
    print(f"打开浏览器访问 http://{HOST}:{PORT}")
    app.run(host=HOST, port=PORT, debug=False)
