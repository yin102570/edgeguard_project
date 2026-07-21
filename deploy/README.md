# EdgeGuard 部署指南（阿里云 ECS + 本地摄像头）

## 架构说明

```
┌─────────────┐         ┌──────────────────────────────┐
│  本地电脑     │         │  阿里云 ECS (Ubuntu 22.04)     │
│ (Windows)    │         │                              │
│ 摄像头+麦克风 │──WS/HTTP──▶│  后端 uvicorn :8000          │
│ app.py       │         │  前端  nginx :80  (dist/)     │
│              │         │                              │
└─────────────┘         └───────────────┬──────────────┘
                                        │ WebSocket 广播
                                        ▼
                              浏览器 http://<ECS公网IP>/
```

- **服务器（ECS）**：只跑后端 + 前端静态资源，**无摄像头**。`CAMERA_ENABLED=0` 关闭服务器端摄像头引擎。
- **本地电脑**：用 `app.py` 打开摄像头/麦克风，把感知与决策结果经 `/api/analyze` 推到服务器。
- **浏览器**：访问 `http://<ECS公网IP>/`，数据经 nginx 反代 + WebSocket 实时下发。

---

## 一、服务器端（阿里云 ECS）

### 1. 安全组放行
在阿里云控制台 → 实例 → 安全组，入方向放行：
- `80/tcp`（前端 + API + WS）
- `22/tcp`（SSH）
- （可选）`443/tcp` 若后续上 HTTPS

> 不要对外暴露 `8000`（后端只监听内网，由 nginx 反代）。

### 2. 一键部署
SSH 登录 ECS 后执行（替换你的 DeepSeek Key）：

```bash
sudo apt-get update
DEEPSEEK_KEY=sk-你的真实Key sudo -E bash deploy/server_setup.sh
```

脚本会自动：装依赖 → 拉代码 → 建 venv → 装后端依赖 → 写 `.env` → 构建前端 →
注册 systemd 服务 + nginx → 开防火墙。

### 3. 验证
```bash
curl http://127.0.0.1:8000/api/health      # 应返回 {"status":"ok",...}
sudo journalctl -u edgeguard -f            # 看后端日志
```
浏览器打开 `http://<ECS公网IP>/` 应看到中控大屏。

---

## 二、本地端（你的电脑，带摄像头）

> 你的本地代码已包含 `BACKEND_URL` 支持，无需改代码。

### 1. 设置后端地址并启动 AI 引擎
```powershell
# PowerShell
$env:BACKEND_URL = "http://<ECS公网IP>"      # 走 nginx 80 端口
python app.py                                 # 打开摄像头，实时推流
```
（`cmd` 用 `set BACKEND_URL=http://<ECS公网IP>`）

### 2. 浏览器查看
打开 `http://<ECS公网IP>/`，左侧驾驶状态、AI 决策、告警会随本地摄像头实时更新。

### 3. 纯链路自测（无需摄像头）
```powershell
python app.py --dry-run
```

---

## 三、更新代码
```bash
# 服务器端
sudo bash -c 'cd /opt/edgeguard && git pull --ff-only'
sudo systemctl restart edgeguard

# 本地端：git pull 后重新运行 python app.py
```

## 四、常见问题
- **前端白屏/接口 404**：检查 nginx 是否运行 `systemctl status nginx`，确认 `location /api/` 反代到 8000。
- **WebSocket 连不上**：确认 nginx 的 `/ws/` 段包含 `Upgrade`/`Connection "upgrade"`。
- **DeepSeek 鉴权失败**：服务器 `.env` 的 `DEEPSEEK_API_KEY` 是否正确（`sudo cat /opt/edgeguard/.env`）。
- **本地 app.py 报后端未启动**：确认 `BACKEND_URL` 指向 ECS 公网 IP，且安全组放行 80。
- **RAG 知识库为空**：后端首次启动会用 FAISS 建索引；若失败会自动降级为关键词匹配（仍可用）。
