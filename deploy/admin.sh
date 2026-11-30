#!/usr/bin/env bash
# 在服务器上管理用户和充值码，用法和电脑上的 admin.py 一样：
#   bash /opt/imgprompt/deploy/admin.sh list
#   bash /opt/imgprompt/deploy/admin.sh codes 20 30
cd /opt/imgprompt && sudo -u imgprompt ./venv/bin/python admin.py "$@"
