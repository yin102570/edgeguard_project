<div align="center">

# 🛡️ EdgeGuard

### 边缘智能驾驶安全多模态交互系统
**Edge-Cloud Hybrid In-Vehicle Multimodal AI Interaction System**

[![Python](https://img.shields.io/badge/Python-3.10+-3776AB?logo=python&logoColor=white)](https://www.python.org)
[![Vue](https://img.shields.io/badge/Vue-3.4-42B883?logo=vue.js&logoColor=white)](https://vuejs.org)
[![FastAPI](https://img.shields.io/badge/FastAPI-0.110+-009688?logo=fastapi&logoColor=white)](https://fastapi.tiangolo.com)
[![LangGraph](https://img.shields.io/badge/LangGraph-0.2+-1C3C3C?logo=langchain&logoColor=white)](https://langchain-ai.github.io/langgraph/)
[![MediaPipe](https://img.shields.io/badge/MediaPipe-0.10-00A8E1?logo=google&logoColor=white)](https://google.github.io/mediapipe/)
[![DeepSeek](https://img.shields.io/badge/DeepSeek-Chat-0066FF)](https://platform.deepseek.com)
[![License](https://img.shields.io/badge/license-MIT-blue.svg)](LICENSE)

> **大模型应用开发实训 · 第 5 组 · 2026.07**
> 感知层全本地 · 决策层边缘-云端混合 · 核心安全功能断网可用

</div>

---

## 📑 目录

- [一、项目背景](#一项目背景)
- [二、核心亮点](#二核心亮点)
- [三、系统架构](#三系统架构)
- [四、目录结构](#四目录结构)
- [五、技术栈](#五技术栈)
- [六、快速开始](#六快速开始)
- [七、核心功能详解](#七核心功能详解)
- [八、离线能力矩阵](#八离线能力矩阵)
- [九、端到端验证报告](#九端到端验证报告)
- [十、团队分工](#十团队分工)
- [十一、待优化项](#十一待优化项)
- [十二、参考声明](#十二参考声明)

---

## 一、项目背景

随着 L2/L3 级辅助驾驶的普及，**驾驶员状态监测（DMS）** 与 **车机多模态交互** 已成为智能座舱的核心能力。本项目作为大模型应用开发实训的成果，探索如何把 **视觉感知 + 语音理解 + 大模型决策** 在车载边缘设备上做有机整合：

| 痛点 | EdgeGuard 方案 |
|------|---------------|
| 隧道/山区/地下车库无网 | 感知层 + 决策层全本地，断网 0 退化 |
| 端侧算力弱 | MediaPipe TFLite + 几何规则分类器，CPU 实时 |
| 决策链路不可解释 | LangGraph StateGraph 全流程可视化 |
| 知识更新难 | FAISS + LLM 的 RAG 方案，车辆手册秒级检索 |
| 多模态割裂 | 眼动/手势/语音/环境四路输入，单一决策中心 |

---

## 二、核心亮点

- ✅ **全链路可运行** —— 13/13 端到端测试通过，3 个进程（后端 / 前端 / AI 引擎）一键启动
- ✅ **三层降级链** —— MediaPipe → OpenCV Haar → noop，摄像头永远不黑屏
- ✅ **边缘-云端自适应路由** —— 实时检测网络，按需切换本地规则 / 远程 LLM
- ✅ **LangGraph 编排** —— 条件路由 + 并行 + 短路，单一入口返回融合决策
- ✅ **RAG 知识库** —— FAISS + HuggingFace Embeddings，本地车辆手册秒级检索
- ✅ **Vue3 中控大屏** —— 实时视频流、AI 决策链路、地图导航、告警面板一体化
- ✅ **多源环境感知** —— 高德 POI + OpenWeatherMap + wttr.in + 离线地标表兜底
- ✅ **GPS 实时追踪** —— 浏览器 `navigator.geolocation` + 50m 变化阈值 + 路径规划

---

## 三、系统架构

```
┌───────────────────────────────────────────────────────────────────┐
│                      感知层  Perception  (全本地)                   │
│                                                                   │
│  ┌─────────────┐  ┌─────────────┐  ┌─────────────┐  ┌─────────┐ │
│  │  摄像头采集  │  │  音频采集   │  │  IMU/环境   │  │  GPS    │ │
│  └──────┬──────┘  └──────┬──────┘  └──────┬──────┘  └────┬────┘ │
│         │                │                │               │      │
│  ┌──────▼────────┐ ┌─────▼──────┐ ┌──────▼──────┐ ┌──────▼───┐  │
│  │ MediaPipe     │ │  关键词引擎  │ │  天气 API   │ │ Leaflet  │  │
│  │ Face Landmark │ │ + Whisper  │ │ + wttr.in  │ │  + OSRM  │  │
│  │ 468 点 + PnP  │ │  20+指令   │ │  离线地标   │ │ 路径规划  │  │
│  │ EAR 眨眼/PnP  │ └────────────┘ └─────────────┘ └──────────┘  │
│  │ 头部姿态       │                                              │
│  └──────┬────────┘                                              │
│         │   ┌────────────┐                                       │
│         └──▶│  Hand      │  几何规则 15+ 手势                     │
│             │ Landmarker │                                       │
│             └────────────┘                                       │
├───────────────────────────────────────────────────────────────────┤
│                  决策层  Decision  (边缘-云端混合)                  │
│                                                                   │
│            ┌──────────────────────────────────┐                   │
│            │       LangGraph StateGraph       │                   │
│            │   (条件路由 + 并行 + 短路回退)     │                   │
│            └──────────┬──────────┬────────────┘                   │
│                       │          │                                │
│              ┌────────▼─┐  ┌─────▼──────┐  ┌──────────────────┐  │
│              │ Safety   │  │Interaction │  │   Environment    │  │
│              │ Agent    │  │  Agent     │  │     Agent        │  │
│              │ 眼动+姿态 │  │ 手势+语音  │  │  天气+时段+路况  │  │
│              │ → 4级风险│  │ → 意图+RAG │  │  → 驾驶建议      │  │
│              │ 本地优先  │  │ 混合路由   │  │  混合路由        │  │
│              └────┬─────┘  └─────┬──────┘  └────────┬─────────┘  │
│                   │              │                  │            │
│                   └──────────────┼──────────────────┘            │
│                                  ▼                               │
│              ┌──────────────────────────────────┐                 │
│              │   边缘-云端路由器 Edge-Cloud Router│                │
│              │   (实时网络感知 + 离线降级)         │                │
│              └──────────────┬───────────────────┘                 │
│                             ▼                                     │
│              ┌──────────────────────────────────┐                 │
│              │   DeepSeek Chat API / 本地模板    │                │
│              └──────────────────────────────────┘                 │
├───────────────────────────────────────────────────────────────────┤
│                    交互层  Interaction                              │
│                                                                   │
│   Vue3 中控大屏  ◀──── WebSocket ────▶  FastAPI 后端 (8000)         │
│   ┌───────────┐  ┌────────────┐  ┌────────────┐  ┌────────────┐ │
│   │ 仪表盘    │  │ AI 决策链  │  │ 导航/天气  │  │ 语音对话   │ │
│   │ 视频流    │  │ 可视化     │  │ 地图/规划  │  │ 历史/播报  │ │
│   └───────────┘  └────────────┘  └────────────┘  └────────────┘ │
└───────────────────────────────────────────────────────────────────┘
```

---

## 四、目录结构

```
edgeguard/
├── app.py                          # 主入口：摄像头采集 + 感知 + 决策 + WebSocket
│
├── modules/                        # 核心模块
│   ├── ai/                         # AI 决策层
│   │   ├── agents/
│   │   │   ├── safety_agent.py     #    安全 Agent：眼动+头部姿态 → 4级风险
│   │   │   ├── interaction_agent.py#    交互 Agent：手势+语音 → 意图+RAG
│   │   │   └── environment_agent.py#    环境 Agent：天气+时段 → 驾驶建议
│   │   ├── deepseek_client.py      #    DeepSeek LLM 客户端（带降级）
│   │   ├── langgraph_orchestrator.py #  LangGraph 状态图编排引擎
│   │   ├── edge_cloud_router.py    #    边缘-云端路由器
│   │   ├── local_decision_engine.py#    本地决策引擎（关键词+手势）
│   │   ├── driver_state_machine.py #    驾驶员状态机
│   │   ├── vehicle_knowledge_base.py#   RAG 知识库（FAISS）
│   │   ├── location_store.py       #    位置共享存储（RLock）
│   │   ├── safe_executor.py        #    异常兜底
│   │   └── multimodal_collector.py #    多模态数据融合采集器
│   │
│   ├── vision/                     # 视觉感知层（全本地，3 级降级）
│   │   ├── face_tracker.py         #    MediaPipe → OpenCV → noop
│   │   ├── hand_gesture.py         #    手势识别 15+ 类
│   │   ├── face_landmarker_v2_with_blendshapes.task
│   │   └── hand_landmarker.task
│   │
│   ├── audio/                      # 语音感知层
│   │   ├── recorder.py             #    音频录制
│   │   └── speech_recognizer.py    #    Whisper 转写
│   │
│   ├── actions/                    # 动作执行层
│   │   └── action_handler.py
│   │
│   └── system/                     # 系统层
│       └── interaction_logger.py
│
├── backend/                        # FastAPI 后端
│   ├── main.py                     #    API 端点 + WebSocket (24 个路由)
│   └── app/
│       ├── camera.py               #    摄像头引擎 + JPEG 推流
│       └── ws/manager.py           #    WebSocket 连接管理
│
├── frontend/                       # Vue3 中控大屏
│   ├── index.html                  #    Leaflet CDN 入口
│   ├── vite.config.js
│   ├── package.json
│   └── src/
│       ├── App.vue                 #    根组件
│       ├── main.js
│       ├── router/
│       └── views/
│           └── DashboardView.vue   #    主仪表盘（摄像头固定右上角）
│       └── components/
│           ├── NavPanel.vue        #    地图/导航/GPS 面板 (300+ 行)
│           ├── VoicePanel.vue      #    语音交互面板 (250+ 行)
│           ├── AiPanel.vue         #    AI 决策面板
│           ├── AlertPanel.vue      #    安全告警面板
│           └── GaugePanel.vue      #    仪表盘面板
│
├── data/                           # 运行时数据
│   ├── knowledge/
│   │   └── vehicle_manual.txt      #    RAG 检索的车辆手册
│   └── logs/
│
├── scripts/                        # 辅助脚本
│   ├── demo_auto.py                #    自动化演示
│   ├── demo_full.py                #    全链路演示
│   ├── demo_camera_speech.py
│   └── test_perception.py
│
├── docs/                           # 文档
├── mobile/                         # H5 移动端（Vue3）
│
├── .env.example                    # 环境变量模板
├── .gitignore                      # Git 忽略规则
├── requirements.txt                # Python 依赖
├── setup.bat                       # Windows 环境安装
├── start.bat                       # Windows 一键启动
├── STARTUP_GUIDE.md                # 启动 + 故障排查指南
├── PROGRESS.md                     # 阶段性进度
├── FINAL_REPORT.md                 # 阶段工作总结
└── README.md                       # ← 你正在读
```

---

## 五、技术栈

| 层级 | 选型 | 用途 |
|------|------|------|
| **视觉感知** | OpenCV · MediaPipe Face Landmarker · MediaPipe Hand Landmarker · PnP | 468 点面部追踪 + 几何手势分类 |
| **语音感知** | Whisper · edge-tts · WebRTC VAD | 语音转写 + 主动播报 |
| **AI 编排** | LangGraph StateGraph · LangChain | 条件路由 / 并行 / 短路的三智能体编排 |
| **大模型** | DeepSeek Chat API · 本地模板降级 | 自然语言理解 + 主动播报生成 |
| **向量检索** | FAISS · sentence-transformers | RAG 车辆手册检索 |
| **地图导航** | Leaflet · 高德瓦片 · OSRM | 地图渲染 + 路径规划 |
| **环境数据** | 高德 POI · OpenWeatherMap · wttr.in | 天气 / 地理反查 |
| **后端** | FastAPI · uvicorn · WebSocket | REST API + 实时推流 |
| **前端** | Vue 3.4 · Vite · Element Plus · ECharts | 中控大屏 + 决策可视化 |
| **工程** | python-dotenv · httpx · concurrent.futures | 配置 / 异步 HTTP / 超时兜底 |

---

## 六、快速开始

### 6.1 环境要求

- **Python** 3.10+
- **Node.js** 18+ （前端构建）
- **Windows 10/11** / macOS / Linux
- **摄像头** 1 个（无摄像头可跑 `--dry-run` 干跑模式）

### 6.2 安装

```bash
# 1. 克隆仓库
git clone https://github.com/<your-username>/edgeguard.git
cd edgeguard

# 2. 安装 Python 依赖
pip install -r requirements.txt

# 3. 配置环境变量
cp .env.example .env
# 编辑 .env，至少填入 DEEPSEEK_API_KEY=sk-xxx
# 申请地址：https://platform.deepseek.com/api_keys

# 4. 安装前端依赖
cd frontend
npm install
cd ..
```

### 6.3 启动

> **方式 A：一键启动（Windows）**
> ```bash
> start.bat
> ```
> 自动拉起后端（8000）+ 前端（5173）+ AI 引擎（摄像头），浏览器自动打开。

> **方式 B：分窗口启动**
> ```bash
> # 终端 1 - 后端
> uvicorn backend.main:app --reload --host 0.0.0.0 --port 8000
>
> # 终端 2 - 前端
> cd frontend && npm run dev
>
> # 终端 3 - AI 引擎
> python app.py                 # 实摄像头模式
> python app.py --dry-run       # 干跑模式（无摄像头，测链路）
> ```

打开浏览器：**http://localhost:5173**

### 6.4 验证

```bash
# 后端健康检查
curl http://localhost:8000/api/dashboard/state

# AI 引擎 dry-run
python app.py --dry-run
# 应看到 4 场景连续运行：normal / distracted / drowsy / aggressive
```

---

## 七、核心功能详解

### 7.1 驾驶员状态监测（DMS）

- **面部 468 点追踪**：MediaPipe Face Landmarker + 自适应 EAR 基线（前 60 帧中位数）
- **眨眼 / 闭眼检测**：EAR 阈值 + 连续帧数过滤
- **头部姿态**：PnP 解算 pitch / yaw / roll，离线
- **三级降级链**：`MediaPipe → OpenCV Haar Cascade → noop`，摄像头永远不黑屏
- **风险分级**：NORMAL / MILD / MODERATE / SEVERE 四级

### 7.2 多模态交互

- **15+ 手势指令**：几何规则分类器（0 CPU 推理成本），覆盖导航 / 媒体 / 电话
- **20+ 语音关键词**：本地正则匹配，断网可用
- **复杂语义问答**：交给 DeepSeek 或本地 RAG 检索
- **TTS 主动播报**：edge-tts 跨平台

### 7.3 AI 决策链（LangGraph）

- **三智能体并行**：Safety / Interaction / Environment 同时跑
- **条件路由**：根据风险等级决定是否触发告警 / 主动播报
- **短路回退**：网络断开自动切本地规则，绝不卡死

### 7.4 实时地图导航

- **Leaflet + 高德瓦片**：CDN 加载，免 Key 即可用
- **GPS 实时定位**：`navigator.geolocation` 浏览器原生 API
- **50m 变化阈值**：避免频繁更新造成 UI 闪烁
- **OSRM 路径规划**：起终点一键规划，实时显示距离 / 时间

### 7.5 多源环境感知

- **天气**：OpenWeatherMap 主用，wttr.in 备用
- **地理反查**：高德 POI 主用，离线地标表（80+ 中国主要城市）兜底
- **驾驶建议**：雨雪 / 雾 / 夜间 → 自动降速 / 开启雾灯 / 提高跟车距离

---

## 八、离线能力矩阵

| 能力 | 断网 | 弱网 | 满网 |
|------|:----:|:----:|:----:|
| 面部追踪 + 眨眼 + 头部姿态 | ✅ | ✅ | ✅ |
| 15+ 手势识别 | ✅ | ✅ | ✅ |
| 20+ 语音关键词指令 | ✅ | ✅ | ✅ |
| 分心告警（三级闪烁+文字） | ✅ | ✅ | ✅ |
| 天气 / 地图瓦片 | ⚠️ 缓存 | ✅ | ✅ |
| AI 主动播报 | ❌ 模板 | ⚠️ 模板 | ✅ LLM |
| 复杂语义问答 | ❌ RAG | ⚠️ RAG | ✅ LLM |
| 驾驶报告生成 | ❌ | ⚠️ | ✅ |

---

## 九、端到端验证报告

> 2026-07-20 全量回归测试

| # | 测试项 | 结果 | 备注 |
|---|--------|:----:|------|
| 1 | 后端启动 / 8000 端口监听 | ✅ | uvicorn |
| 2 | 前端构建 / 2163 modules | ✅ | Vite |
| 3 | AI 引擎 dry-run 4 场景 | ✅ | normal / distracted / drowsy / aggressive |
| 4 | 摄像头 3 级降级 | ✅ | MediaPipe 失败 → OpenCV → noop |
| 5 | `/api/dashboard/state` 聚合 | ✅ | 6 子模块一次返回 |
| 6 | `/api/voice/process` 文本/语音 | ✅ | 关键词 / InteractionAgent / RAG 三级 |
| 7 | `/api/location` GPS 写入 | ✅ | 浏览器 watchPosition 50m 节流 |
| 8 | `/api/environment` 城市反查 | ✅ | 高德 → 离线地标 80+ |
| 9 | `/api/weather` 多源兜底 | ✅ | OWM → wttr.in → 离线 |
| 10 | `/api/navigation/route` 路径 | ✅ | OSRM 6s 超时降级 |
| 11 | NavPanel 地图 + 导航 | ✅ | Leaflet + 高德瓦片 |
| 12 | VoicePanel 8 快捷指令 | ✅ | 文本/对话/历史/TTS |
| 13 | DashboardView 摄像头固定右上角 | ✅ | 320×240 fixed |

**结论：13/13 通过，系统进入演示就绪态。**

---

## 十、团队分工

| 岗位 | 职责 | 主要交付 |
|------|------|---------|
| **A 岗** — 安全感知 | 面部追踪 / 眨眼 / 头部姿态 / 风险分级 | `modules/vision/face_tracker.py` · `safety_agent.py` |
| **B 岗** — 交互理解 | 手势 / 语音 / RAG / DeepSeek 接入 | `interaction_agent.py` · `voice_panel.vue` · `vehicle_knowledge_base.py` |
| **C 岗** — 环境与动作 | 天气 / 地图 / 导航 / 路径规划 / 告警执行 | `environment_agent.py` · `nav_panel.vue` · `action_handler.py` |
| **Master** — 集成 + 答辩 | 端到端集成 / 故障排查 / 文档 / 答辩材料 | `app.py` · `backend/main.py` · `README.md` |

---

## 十一、待优化项

| 优先级 | 事项 | 说明 |
|:------:|------|------|
| 🟡 中 | `fatigue_predictor.py` 7 维滑动窗口 | 趋势建模接口已定义，模型未训练 |
| 🟡 中 | 端到端延迟监控 | 当前未做 P50/P95 埋点 |
| 🟢 低 | 移动端 `mobile/` H5 适配 | 已在仓，独立打包 |
| 🟢 低 | 单元测试覆盖率 | `scripts/test_perception.py` 覆盖感知层，决策层未覆盖 |
| 🟢 低 | 多语言（中/英）播报 | edge-tts 支持，待接入 |
| 🟢 低 | Docker 化部署 | 适合边缘设备（RK3588 / Jetson）移植 |

---

## 十二、参考声明

本项目**感知层**（视觉/语音底层管线）的架构设计参考了开源项目 [In-Vehicle-Multimodal-Interaction-System](https://github.com/1Reminding/In-Vehicle-Multimodal-Interaction-System)，特此致谢。

**边缘计算决策层 · LangGraph Agent 编排层 · RAG 知识库 · FastAPI 后端 · Vue3 前端** 均为本团队自主设计与实现。

---

<div align="center">

**中软国际 · 大模型应用开发实训 · 第 5 组**
**2026.07.17 → 2026.07.21**

Made with ❤️ by EdgeGuard Team

</div>
