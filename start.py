"""双击 启动.bat 时运行的小程序：检查设置，打开浏览器，启动网站。"""
import shutil
import subprocess
import sys
import threading
import time
import traceback
import webbrowser
from pathlib import Path

BASE = Path(__file__).resolve().parent
ENV = BASE / "设置.env"


def main():
    if not ENV.exists():
        shutil.copy(BASE / "设置.env.example", ENV)
        print("已新建 设置.env，请在弹出的记事本里填好密钥，保存后再双击 启动.bat。")
        subprocess.Popen(["notepad.exe", str(ENV)])
        return

    sys.path.insert(0, str(BASE))
    import app as site

    url = f"http://127.0.0.1:{site.PORT}"
    threading.Thread(target=lambda: (time.sleep(1.5), webbrowser.open(url)), daemon=True).start()
    print("网站已启动：", url)
    print("用完关掉这个黑窗口，网站就停了。")
    site.app.run(host=site.HOST, port=site.PORT, debug=False)


if __name__ == "__main__":
    try:
        main()
    except Exception:
        print("启动出错了，把下面的内容截图发给我：\n")
        traceback.print_exc()
    input("\n按回车键关闭窗口……")
