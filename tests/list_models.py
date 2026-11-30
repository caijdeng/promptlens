"""列出这个密钥能用的、能看图的模型。运行：python tests/list_models.py"""
import json
import sys
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
import app as site  # noqa: E402

base = site.API_URL.rsplit("/chat/completions", 1)[0]
req = urllib.request.Request(base + "/models", headers={"Authorization": f"Bearer {site.API_KEY}"})
with urllib.request.urlopen(req, timeout=60) as r:
    ids = sorted(m["id"] for m in json.loads(r.read())["data"])
print("共", len(ids), "个模型")
for i in ids:
    if "vl" in i or "omni" in i or "qvq" in i:
        print(i)
