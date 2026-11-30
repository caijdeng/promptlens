"""真的调用一次生图接口（会花一张图的钱）。运行：python tests/live_image.py"""
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
import app as site  # noqa: E402

res = json.loads((ROOT / "tests" / "sample" / "live_result.json").read_text(encoding="utf-8"))
data = site.ask_image(res["zh"], res.get("negative", ""), site.SIZES["1:1"])
out = ROOT / "tests" / "sample" / "live_image.png"
out.write_bytes(data)
print("成功，", len(data), "字节，存到", out)
