# PromptLens project rules

PromptLens turns an uploaded image into prompts for AI art tools, and can draw a new image from them.

## Stack
- Python (Flask) backend in `app.py`, SQLite in `db.py`, SMTP mail in `mailer.py`.
- One-page front end in `static/index.html`.
- Vision model: Qwen3-VL. Image model: Qwen-Image (Alibaba Bailian).

## Rules for any change
- Secrets live only in `设置.env`. Never commit it. Never print keys in logs.
- Credits are taken before an AI call and refunded if the call fails.
- Prompt-writing rules in `prompt.md` are our own text. Do not copy text from unlicensed projects.
- `.bat` files must stay English only (Chinese text breaks on Windows). Checks and messages go in Python.
- Run `tests/test_app.py` after every change. All tests must pass.
- Keep steps small: one feature, then tests, then the next.
