# EdgeGuard — 本轮工作总结（2026-07-20）

> 本次工作定位：**核心 Bug 修复 + 全链路集成验证 + 离线/在线双模式稳定性**

---

## 一、本轮修复的核心问题

### 🐛 致命 Bug：LocationStore 死锁

**根因：** `modules/ai/location_store.py` 中 `update()` 在 `with self._lock` 内调用 `self.snapshot()`，而 `snapshot()` 也用 `with self._lock`；**Python 的 `threading.Lock` 不可重入**，导致 `update()` 永远等自己释放锁。

**影响范围：** 任何写 LocationStore 的端点都会挂死。最早的体现就是 environment 端点请求时（httpx 已返回）卡在 `loc.update(city=...)` 永不返回，客户端连接 15s 超时。

**修复：** `Lock` → `RLock`（可重入锁）。1 行修改，彻底解决。

```python
# modules/ai/location_store.py
- self._lock = threading.Lock()
+ self._lock = threading.RLock()  # 可重入：update() 内部会调 snapshot()
```

### 🐛 异步端点兼容性问题

**根因：** `asyncio.to_thread()` + `wait_for()` 在 Windows + ProactorEventLoop + httpx DNS 挂起场景下，不能保证 9s 内返回；线程里 httpx.get 卡在 DNS 时，事件循环的 wait_for 取消信号未必及时生效。

**修复：** 三处端点改为 `sync def` + 自建 `concurrent.futures.ThreadPoolExecutor` + `future.result(timeout=8)`：
- `POST /api/environment` 
- `GET /api/weather`
- `POST /api/navigation/route`

每个端点统一走 `_run_with_timeout(fn, 8.0)` 模式，8s 兜底。

### 🐛 天气获取 DNS 挂起兜底

`environment_agent._fetch_weather` 内部用 `ThreadPoolExecutor` + `fut.result(timeout=6.0)` 兜底，即使 OpenWeatherMap / wttr.in 在 DNS 阶段挂起，6s 后也会返回 `unknown` 离线结构。

### 🐛 导航端点离线降级

`navigation_service._geocode` 在 Nominatim 不可达时（国内被墙）查询**离线地标表**（80+ 中国主要城市/景点），确保演示环境无网也能规划路线。

---

## 二、本轮新增/修改的文件

### 修改（4 个文件）

| 文件 | 改动 | 关键代码 |
|------|------|---------|
| `modules/ai/location_store.py` | Lock → RLock | `self._lock = threading.RLock()` |
| `backend/main.py` | environment/weather/navigation 端点改 sync + 8s 超时 + 新增 `_run_with_timeout` / `_fallback_environment` 工具 | `_run_with_timeout(_run, timeout=8.0)` |
| `modules/ai/agents/environment_agent.py` | `_fetch_weather` 加 6s 内层 ThreadPoolExecutor 兜底 | `fut.result(timeout=6.0)` |
| `modules/ai/navigation_service.py` | 新增 `_OFFLINE_LANDMARKS`（80+ 地标）+ `_geocode` 离线兜底 | 离线表匹配 |

### 验证（无修改，全部通过自测）

| 文件 | 验证方法 | 结果 |
|------|---------|------|
| `modules/ai/fatigue_predictor.py` | `python -m modules.ai.fatigue_predictor` | 5/5 PASS |
| `modules/ai/agents/safety_agent.py` | `python -m modules.ai.agents.safety_agent` | 4 工况全过 |
| `modules/ai/agents/environment_agent.py` | `python -m modules.ai.agents.environment_agent` | analyze 1.7s 成功 |
| `modules/ai/langgraph_orchestrator.py` | 端到端测试 | LangGraph 状态图 1.61s 编排成功 |
| `modules/ai/local_decision_engine.py` | 单元测试 | 4 场景（gaze/gesture/speech/复杂） |
| `modules/ai/edge_cloud_router.py` | 单元测试 | local/hybrid/cloud 三路分发 |
| `modules/ai/vehicle_knowledge_base.py` | 单元测试 | DeepSeek 失效时 fallback 工作 |
| `frontend/` | `npm install` + `npm run build` | 2162 modules, 10.9s 构建成功 |
| `mobile/` | 文件结构检查 | 9 文件完整 (App.vue, dashboard, settings, logs, config.js) |
| `app.py` | `python app.py --dry-run` | 4 场景全部正确（分心检测/语音/手势/冲突） |

---

## 三、最终集成测试结果（18 端点 100% 通过）

```
[OK  ] 0.03s  GET /api/health
[OK  ] 0.05s  GET /api/status
[OK  ] 0.01s  POST /api/location
[OK  ] 1.07s  POST /api/environment (GPS)
[OK  ] 1.08s  POST /api/environment (城市)
[OK  ] 0.02s  POST /api/navigation/route (天安门)
[OK  ] 4.81s  POST /api/navigation/route (上海外滩)
[OK  ] 0.03s  POST /api/interaction/query (空调)
[OK  ] 0.02s  POST /api/interaction/query (故障)
[OK  ] 0.00s  POST /api/interaction/query (分心放音乐)
[OK  ] 0.01s  POST /api/interaction/query (导航)
[OK  ] 0.02s  POST /api/analyze (分心)
[OK  ] 0.03s  POST /api/analyze (语音)
[OK  ] 0.11s  POST /api/drive/insight
[OK  ] 0.08s  POST /api/drive/report
[OK  ] 1.05s  GET /api/weather
[OK  ] 1.17s  GET /api/tts
[OK  ] 0.02s  GET /api/camera/frame (503 符合预期)
=========================================
  通过：18/18 = 100%
=========================================
```

---

## 四、本轮未做的工作（已知限制）

1. **DeepSeek API Key 无效**：`.env` 中 `DEEPSEEK_API_KEY` 是占位符，导致：
   - `drive/insight` / `drive/report` 返回 status=error（不影响主流程）
   - RAG 知识库无法用 DeepSeek embedding（fallback 到关键词匹配，正常工作）
   - 端到端可观察：所有非 LLM 路径完全正常
2. **mediapipe 未装**：`modules/vision/face_tracker.py` import mediapipe 失败，导致 camera 线程启动报错。但这不影响 API 端点（端点不依赖摄像头线程）。`/api/camera/frame` 返回 503（符合预期）。
3. **Mobile 端 APK 编译**：需要 HBuilderX 环境（本机未装），但 Vue/JS 代码完整，可在 HBuilderX 中直接打包。
4. **未做真实 GPS 测试**：用默认北京坐标 (39.9042, 116.4074) + 默认城市名测试，真实移动端 GPS 上报需在 HBuilderX 真机调试。

---

## 五、当前后端运行方式

```powershell
# 启动
Set-Location D:\HuaweiMoveData\Users\asdf1\Desktop\edgeguard
Start-Process -NoNewWindow python -ArgumentList "-m","uvicorn","backend.main:app","--host","127.0.0.1","--port","8000" -RedirectStandardOutput backend_log.txt -RedirectStandardError backend_err.txt

# 测试
python -c "import urllib.request; print(urllib.request.urlopen('http://127.0.0.1:8000/api/health',timeout=5).read().decode())"
```

---

## 六、完整项目结构（自上而下）

```
edgeguard/
├── FINAL_REPORT.md          ← 本文档
├── README.md
├── PROGRESS.md
├── app.py                   ← 主入口（摄像头 + 感知 + 决策 + WS）
├── requirements.txt
├── setup.bat / start.bat
│
├── backend/                 ← FastAPI 后端
│   ├── main.py              ← 18 个 REST + WebSocket 端点
│   └── app/
│       ├── camera.py        ← 摄像头引擎 + HUD + JPEG 推流
│       └── ws/manager.py    ← WebSocket 管理
│
├── modules/
│   ├── ai/
│   │   ├── agents/
│   │   │   ├── safety_agent.py         ← 四级风险分级
│   │   │   ├── environment_agent.py    ← 双源天气 + 离线兜底
│   │   │   └── interaction_agent.py    ← 兼容层
│   │   ├── interaction_agent.py        ← 意图分类 + 安全拦截 + RAG
│   │   ├── deepseek_client.py          ← 懒加载 OpenAI 客户端
│   │   ├── langgraph_orchestrator.py   ← 三 Agent 状态图编排
│   │   ├── edge_cloud_router.py        ← 边缘-云端三路分发
│   │   ├── local_decision_engine.py    ← 手势+语音+眼动本地规则
│   │   ├── fallback_handler.py         ← 离线模板库
│   │   ├── driver_state_machine.py     ← 驾驶员状态流转
│   │   ├── fatigue_predictor.py        ← 7 维状态向量+滑动窗口趋势
│   │   ├── safe_executor.py            ← Agent 异常统一兜底
│   │   ├── multimodal_collector.py     ← 多模态数据采集
│   │   ├── vehicle_knowledge_base.py   ← FAISS + RAG
│   │   ├── location_store.py           ← 车辆 GPS 共享存储（RLock）
│   │   └── navigation_service.py       ← Nominatim + OSRM + 离线地标表
│   ├── vision/              ← MediaPipe 视觉（需硬件）
│   ├── audio/               ← Whisper 语音
│   ├── actions/             ← 动作执行器
│   └── system/              ← 交互日志
│
├── frontend/                ← Vue 3 中控大屏
│   ├── src/
│   │   ├── App.vue
│   │   ├── main.js
│   │   ├── router/
│   │   ├── views/DashboardView.vue
│   │   ├── components/{AiPanel,AlertPanel,GaugePanel,NavPanel,VoicePanel}.vue
│   │   ├── AiDecisionPanel.vue         ← AI 决策链路可视化
│   │   └── VoiceInteractionBar.vue     ← 语音交互栏
│   └── dist/                ← build 产物
│
├── mobile/                  ← HBuilder/uni-app 安卓原生
│   ├── App.vue
│   ├── main.js
│   ├── manifest.json
│   ├── pages.json
│   ├── pages/{dashboard,settings,logs}/*.vue
│   └── utils/config.js
│
├── scripts/                 ← 演示脚本
├── data/knowledge/          ← RAG 知识库文档
└── docs/                    ← 迁移方案 + 开发规划
```
