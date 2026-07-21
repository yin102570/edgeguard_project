# EdgeGuard 启动配置指南

> 完整启动 EdgeGuard 全链路系统（后端 + 前端 + AI 引擎）

## 1. 配置 DeepSeek API Key（必需）

### 1.1 申请 Key
1. 访问 https://platform.deepseek.com/api_keys
2. 登录/注册 → 「API Keys」 → 「Create new secret key」
3. 复制 Key（格式 `sk-xxxxxxxx...`，**关闭弹窗后无法再次查看完整 Key**）

### 1.2 填入 .env
打开 `D:\HuaweiMoveData\Users\asdf1\Desktop\edgeguard\.env`，把：
```
DEEPSEEK_API_KEY=
```
改为：
```
DEEPSEEK_API_KEY=sk-你的真实Key
```

保存即可（无需重启服务，DeepSeekClient 内部懒加载，调用时才读取）。

## 2. 启动后端（FastAPI :8000）

打开 **PowerShell 终端 1**：

```powershell
Set-Location 'D:\HuaweiMoveData\Users\asdf1\Desktop\edgeguard'
python -m uvicorn backend.main:app --host 127.0.0.1 --port 8000
```

看到以下日志说明启动成功：
```
INFO:     Uvicorn running on http://127.0.0.1:8000 (Press CTRL+C to quit)
INFO:     Application startup complete.
```

API 文档：访问 http://127.0.0.1:8000/docs

## 3. 启动前端（Vue3 :5173）

打开 **PowerShell 终端 2**：

```powershell
Set-Location 'D:\HuaweiMoveData\Users\asdf1\Desktop\edgeguard\frontend'
npm install        # 第一次需要安装依赖
npm run dev
```

看到：
```
  VITE v5.x.x  ready in xxx ms
  ➜  Local:   http://localhost:5173/
```

浏览器访问 http://localhost:5173 即可看到 EdgeGuard 中控大屏。

## 4. 启动 AI 引擎（三种模式）

打开 **PowerShell 终端 3**：

### 4.1 干跑模式（推荐先测，不需要硬件）
```powershell
Set-Location 'D:\HuaweiMoveData\Users\asdf1\Desktop\edgeguard'
python app.py --dry-run
```
会跑 4 个场景（分心检测/语音指令/手势指令/分心+语音冲突），
输出 AI 决策链路，验证整个 LangGraph 编排+DeepSeek 流程。

### 4.2 完整模式（需要摄像头）
```powershell
python app.py
```
打开摄像头+MediaPipe 面部追踪+手势识别+AI 决策+WebSocket 推流。
按 `Q` 或 `ESC` 退出。

### 4.3 纯 API 测试（不需要 app.py）
直接用 curl/PowerShell 测后端：
```powershell
# 健康检查
Invoke-RestMethod http://127.0.0.1:8000/api/health

# 测试 DeepSeek 集成（驾驶洞察）
Invoke-RestMethod -Method Post `
  -Uri http://127.0.0.1:8000/api/drive/insight `
  -ContentType "application/json" `
  -Body '{"gaze_pattern":"视线偏左持续4秒","attention":75}'

# 测试导航
Invoke-RestMethod -Method Post `
  -Uri http://127.0.0.1:8000/api/navigation/route `
  -ContentType "application/json" `
  -Body '{"destination":"北京天安门","lat":39.9042,"lon":116.4074}'

# 测试环境分析
Invoke-RestMethod -Method Post `
  -Uri http://127.0.0.1:8000/api/environment `
  -ContentType "application/json" `
  -Body '{"lat":39.9042,"lon":116.4074}'
```

## 5. 验证 DeepSeek Key 是否生效

填好 Key 后，运行：
```powershell
Set-Location 'D:\HuaweiMoveData\Users\asdf1\Desktop\edgeguard'
python -c "from modules.ai.deepseek_client import deepseek_client; print('API Key 前缀:', deepseek_client._api_key[:8] + '...')"
```
应输出：
```
API Key 前缀: sk-xxxxxx...
```

如果输出 `API Key 前缀:`（空），说明 .env 没读成功，检查：
- 文件路径是否在项目根目录
- Key 是不是直接写在 `DEEPSEEK_API_KEY=` 后面
- 文件编码是不是 UTF-8（不能有 BOM）

## 6. 一键启动（可选）

项目根目录 `start.bat` 提供一键启动，但 VENV 路径写死了旧机器：
```bat
set VENV=D:\subject\short_term\edgeguard-venv\Scripts
```
如需用虚拟环境，编辑 `start.bat` 把上面改成你本机 venv 路径。

## 7. 停止服务

三个终端都按 `Ctrl + C` 停止。

---

## 故障排查

| 现象 | 原因 | 解决 |
|------|------|------|
| `ModuleNotFoundError: No module named 'fastapi'` | 没装依赖 | `pip install -r requirements.txt` |
| `/api/drive/insight` 返回 `status=error` | Key 无效/欠费/被墙 | 重新申请 Key 或查 platform.deepseek.com 用量 |
| 前端 404/跨域 | 后端没启 | 先启动 8000 端口的后端 |
| `mediapipe` 报错 | 可选依赖 | 不影响 API 端点，已 try/except 保护 |
| TTS 端点 500 | edge-tts 联网 | 正常，会返回 fallback JSON |
| Nominatim 不可达 | OpenStreetMap 国内被墙 | 已在 navigation_service 加 80+ 离线地标兜底 |

---

## 完整架构示意

```
┌──────────────┐   ┌──────────────┐   ┌──────────────┐
│   浏览器      │   │  PowerShell 1 │   │ PowerShell 3  │
│  5173 前端    │   │  8000 后端    │   │  app.py AI引擎│
│  (Vue3 大屏)  │   │  (FastAPI)    │   │ (LangGraph)   │
└──────┬───────┘   └──────┬───────┘   └──────┬───────┘
       │ HTTP/WS          │ HTTP              │ HTTP
       └──────────────────┴───────────────────┘
                          │
                   DeepSeek API
                   (需要 .env Key)
```
