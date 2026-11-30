"""真的调用一次 AI 接口试一张图（不经过登录和扣次数）。运行：python tests/live_try.py [图片路径]"""
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
import app as site  # noqa: E402

img = Path(sys.argv[1]) if len(sys.argv) > 1 else ROOT / "tests" / "sample" / "powder.jpg"
result = site.ask_ai(img.read_bytes(), "image/jpeg", "")
out = ROOT / "tests" / "sample" / "live_result.json"
out.write_text(json.dumps(result, ensure_ascii=False, indent=2), encoding="utf-8")
print("成功，结果已存到", out)
