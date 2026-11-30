#!/usr/bin/env bash
# 在新买的 Ubuntu 服务器上，用 root 运行一次：
#   bash setup.sh 你的域名
# 会做：装好运行环境、把网站放到 /opt/imgprompt、开机自启、自动 https、每天备份。
set -euo pipefail

DOMAIN="${1:-}"
if [[ -z "$DOMAIN" ]]; then
  echo "用法: bash setup.sh 你的域名   例如 bash setup.sh img.example.com"
  exit 1
fi
if [[ ! "$DOMAIN" =~ ^[A-Za-z0-9.-]+$ ]]; then
  echo "域名格式不对: $DOMAIN"
  exit 1
fi

HERE="$(cd "$(dirname "$0")/.." && pwd)"   # 解压出来的网站文件夹
APP=/opt/imgprompt

echo "== 1/6 安装软件 =="
export DEBIAN_FRONTEND=noninteractive
apt-get update -y
apt-get install -y python3 python3-venv sqlite3 caddy

echo "== 2/6 建一个专门跑网站的用户 =="
id imgprompt >/dev/null 2>&1 || useradd --system --home "$APP" --shell /usr/sbin/nologin imgprompt

echo "== 3/6 复制网站文件 =="
mkdir -p "$APP"
if [[ "$HERE" != "$APP" ]]; then
  # 已经在线上的数据（用户、积分）不覆盖
  if [[ -f "$APP/data/site.db" ]]; then
    echo "服务器上已有用户数据，只更新程序，data 文件夹和 设置.env 不动"
    for f in "$HERE"/* "$HERE"/.[!.]*; do
      name="$(basename "$f")"
      [[ "$name" == "data" || "$name" == "设置.env" ]] && continue
      cp -a "$f" "$APP/"
    done
  else
    cp -a "$HERE/." "$APP/"
  fi
fi
mkdir -p "$APP/data/images" "$APP/backups"
chown -R imgprompt:imgprompt "$APP"
chmod 600 "$APP/设置.env" "$APP/data/secret.key" 2>/dev/null || true

echo "== 4/6 安装 Python 库 =="
sudo -u imgprompt python3 -m venv "$APP/venv"
sudo -u imgprompt "$APP/venv/bin/pip" install -q --upgrade pip
sudo -u imgprompt "$APP/venv/bin/pip" install -q flask waitress

echo "== 5/6 设置开机自启 =="
cat > /etc/systemd/system/imgprompt.service <<EOF
[Unit]
Description=图片转提示词网站
After=network-online.target

[Service]
User=imgprompt
WorkingDirectory=$APP
Environment=BEHIND_PROXY=1
Environment=COOKIE_SECURE=1
ExecStart=$APP/venv/bin/waitress-serve --host 127.0.0.1 --port 5000 --threads 8 app:app
Restart=always
RestartSec=3
NoNewPrivileges=true
ProtectSystem=full
PrivateTmp=true

[Install]
WantedBy=multi-user.target
EOF
systemctl daemon-reload
systemctl enable --now imgprompt
systemctl restart imgprompt

echo "== 6/6 自动 https 和每天备份 =="
cat > /etc/caddy/Caddyfile <<EOF
$DOMAIN {
    encode gzip
    request_body {
        max_size 12MB
    }
    reverse_proxy 127.0.0.1:5000
}
EOF
systemctl reload caddy || systemctl restart caddy

cat > /etc/cron.daily/imgprompt-backup <<EOF
#!/bin/sh
sqlite3 $APP/data/site.db ".backup $APP/backups/site-\$(date +%F).db"
find $APP/backups -name 'site-*.db' -mtime +14 -delete
chown -R imgprompt:imgprompt $APP/backups
EOF
chmod +x /etc/cron.daily/imgprompt-backup

sleep 2
if curl -fsS http://127.0.0.1:5000/api/status >/dev/null; then
  echo
  echo "装好了！打开 https://$DOMAIN 试试（刚装好时 https 证书要等一两分钟）。"
else
  echo "网站没启动起来，运行这条看原因： journalctl -u imgprompt -n 50"
  exit 1
fi
