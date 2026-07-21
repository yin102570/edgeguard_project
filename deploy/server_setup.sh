#!/usr/bin/env bash
# ============================================================================
# EdgeGuard 阿里云 ECS (Ubuntu 22.04) 一键部署脚本
# ----------------------------------------------------------------------------
# 架构：服务器端只跑「后端 + 前端」，摄像头/麦克风在「本地电脑」，
#       由本地 app.py 采集后经 /api/analyze 推送到服务器，再经 WebSocket 下发前端。
#
# 用法（在 ECS 上以 root 执行，DEEPSEEK_KEY 通过环境变量传入）：
#   DEEPSEEK_KEY=sk-xxxx sudo -E bash deploy/server_setup.sh
#
# 可选环境变量：
#   DEPLOY_USER=ubuntu        部署用户（默认 ubuntu）
#   SKIP_FRONTEND_BUILD=1     跳过前端构建（可本地 build 后上传 dist）
# ============================================================================
set -euo pipefail

DEPLOY_USER="${DEPLOY_USER:-ubuntu}"
APP_DIR="/opt/edgeguard"
VENV="$APP_DIR/venv"

echo "==> [1/7] 更新系统并安装基础依赖"
apt-get update
DEBIAN_FRONTEND=noninteractive apt-get install -y \
  python3.10-venv python3-pip nginx git curl ffmpeg build-essential ca-certificates

echo "==> [2/7] 获取代码（已存在则 git pull）"
if [ -d "$APP_DIR/.git" ]; then
  git -C "$APP_DIR" pull --ff-only
else
  read -r -p "请输入仓库地址 (默认 https://github.com/yin102570/edgeguard_project.git): " REPO
  REPO="${REPO:-https://github.com/yin102570/edgeguard_project.git}"
  git clone "$REPO" "$APP_DIR"
fi

echo "==> [3/7] 创建 Python 虚拟环境并安装后端依赖"
python3 -m venv "$VENV"
"$VENV/bin/pip" install --upgrade pip
"$VENV/bin/pip" install -r "$APP_DIR/deploy/requirements.server.txt"

echo "==> [4/7] 配置 .env（DeepSeek Key）"
if [ ! -f "$APP_DIR/.env" ]; then
  cp "$APP_DIR/.env.example" "$APP_DIR/.env"
fi
if [ -n "${DEEPSEEK_KEY:-}" ]; then
  if grep -q "^DEEPSEEK_API_KEY=" "$APP_DIR/.env"; then
    sed -i "s#^DEEPSEEK_API_KEY=.*#DEEPSEEK_API_KEY=${DEEPSEEK_KEY}#" "$APP_DIR/.env"
  else
    echo "DEEPSEEK_API_KEY=${DEEPSEEK_KEY}" >> "$APP_DIR/.env"
  fi
  echo "    已将 DEEPSEEK_API_KEY 写入 .env"
else
  echo "    未提供 DEEPSEEK_KEY，请手动编辑 $APP_DIR/.env 填入 DEEPSEEK_API_KEY"
fi

echo "==> [5/7] 构建前端（安装 Node 18 并 npm build）"
if [ "${SKIP_FRONTEND_BUILD:-0}" != "1" ]; then
  if ! command -v node >/dev/null 2>&1; then
    curl -fsSL https://deb.nodesource.com/setup_18.x | bash -
    apt-get install -y nodejs
  fi
  cd "$APP_DIR/frontend"
  npm install
  npm run build
  cd "$APP_DIR"
else
  echo "    SKIP_FRONTEND_BUILD=1，跳过前端构建（可本地 build 后上传 dist）"
fi

echo "==> [6/7] 安装 systemd 服务与 nginx"
cp "$APP_DIR/deploy/edgeguard.service" /etc/systemd/system/edgeguard.service
sed -i "s/^User=.*/User=$DEPLOY_USER/" /etc/systemd/system/edgeguard.service
chown -R "$DEPLOY_USER:$DEPLOY_USER" "$APP_DIR"
systemctl daemon-reload
systemctl enable edgeguard
systemctl restart edgeguard

cp "$APP_DIR/deploy/nginx_edgeguard.conf" /etc/nginx/sites-available/edgeguard
ln -sf /etc/nginx/sites-available/edgeguard /etc/nginx/sites-enabled/edgeguard
rm -f /etc/nginx/sites-enabled/default
nginx -t
systemctl restart nginx

echo "==> [7/7] 开放防火墙端口"
ufw allow 22/tcp
ufw allow 80/tcp
ufw allow 443/tcp
ufw --force enable || true

echo ""
echo "===== 部署完成 ====="
echo "前端访问:        http://<ECS公网IP>/"
echo "后端健康检查:    curl http://127.0.0.1:8000/api/health"
echo "查看后端日志:    sudo journalctl -u edgeguard -f"
echo ""
echo "下一步（本地电脑）: 见 deploy/README.md 『本地端』章节"
