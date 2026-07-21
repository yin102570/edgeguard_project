"""
EdgeGuard Backend — FastAPI + WebSocket + 摄像头引擎

启动: cd backend && uvicorn main:app --reload --port 8000
"""
import sys, os
import time
import logging
import asyncio
from contextlib import asynccontextmanager
from typing import Optional

# 项目根目录加入 path，让 backend 代码能 import modules
_project_root = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if _project_root not in sys.path:
    sys.path.append(_project_root)

# backend 目录本身加入 path 最前，确保 `import app` 解析到 backend/app/
# （根目录的 app.py 会抢占 app 模块名，这里优先让 backend/app 成为包）
_backend_dir = os.path.dirname(os.path.abspath(__file__))
if _backend_dir not in sys.path:
    sys.path.insert(0, _backend_dir)

from fastapi import FastAPI, WebSocket, WebSocketDisconnect
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import StreamingResponse
from pydantic import BaseModel
from app.ws.manager import ws_manager

logger = logging.getLogger(__name__)


@asynccontextmanager
async def lifespan(app: FastAPI):
    """应用生命周期：启动/停止摄像头引擎"""
    global _loop
    _loop = asyncio.get_event_loop()
    from app.camera import start, stop
    start(ws_manager)
    logger.info("摄像头引擎已启动")
    # 周期性环境广播（天气/风险），让 NavPanel/移动端自动刷新
    env_task = asyncio.create_task(_periodic_environment_broadcast())
    yield
    env_task.cancel()
    stop()
    logger.info("摄像头引擎已停止")


async def _periodic_environment_broadcast():
    """每 15 秒用当前位置分析环境并广播，无需前端轮询"""
    # 启动 3 秒后立即推一次（让前端快速拿到数据）
    await asyncio.sleep(3)
    await _do_env_broadcast()
    while True:
        await asyncio.sleep(15)
        await _do_env_broadcast()


async def _do_env_broadcast():
    try:
        from modules.ai.agents.environment_agent import EnvironmentAgent
        from modules.ai.location_store import get_location_store
        lat, lon = get_location_store().get_coords()
        if lat is None or lon is None:
            # 默认北京
            lat, lon = 39.9042, 116.4074
        # 强制规则模式避免无 Key 卡死
        EnvironmentAgent._llm_disabled = True
        agent = EnvironmentAgent()
        data = agent.analyze({"lat": lat, "lon": lon})
        await ws_manager.broadcast({"type": "environment", "data": data})
    except Exception as e:
        logger.warning(f"周期环境广播失败: {e}")


app = FastAPI(title="EdgeGuard API", version="1.0.0", lifespan=lifespan)
app.add_middleware(CORSMiddleware, allow_origins=["*"], allow_methods=["*"], allow_headers=["*"])


@app.get("/api/health")
def health():
    return {"status": "ok", "system": "EdgeGuard"}


@app.get("/api/tts")
async def tts(text: str = ""):
    """神经网络语音合成 — 免费微软公开API，接近真人"""
    if not text:
        return {"error": "no text"}
    import edge_tts, tempfile, os
    tmp = tempfile.NamedTemporaryFile(suffix=".mp3", delete=False)
    tmp.close()
    try:
        communicate = edge_tts.Communicate(text, "zh-CN-XiaoxiaoNeural")
        await communicate.save(tmp.name)
        from fastapi.responses import FileResponse
        return FileResponse(tmp.name, media_type="audio/mpeg",
                           headers={"Cache-Control": "no-cache"})
    except Exception as e:
        return {"error": str(e)[:100]}


@app.get("/api/camera/frame")
def camera_frame(landmarks: str = "1"):
    """返回最新摄像头帧（JPEG）+ 状态在响应头。landmarks=0 关闭面部标记"""
    from app.camera import get_frame, get_state, set_landmarks
    from fastapi.responses import Response

    set_landmarks(landmarks != "0")
    frame = get_frame()
    if frame is None:
        return Response(status_code=503)

    headers = {
        "Cache-Control": "no-cache, no-store, must-revalidate",
        "Access-Control-Expose-Headers": "X-Gaze, X-Gesture, X-Action, X-Alert, X-Severity, X-Duration, X-GestureHint, X-Confidence",
    }
    state = get_state()
    if state:
        headers["X-Gaze"] = state.get("gaze", "")
        headers["X-Gesture"] = state.get("gesture", "")
        headers["X-Action"] = state.get("action_code", "")
        headers["X-Severity"] = state.get("severity", "normal")
        headers["X-Duration"] = str(state.get("duration", 0))
        headers["X-Alert"] = "1" if state.get("alert") else "0"
        headers["X-GestureHint"] = state.get("gesture_hint", "")
        headers["X-Confidence"] = str(state.get("confidence", 0.8))

    return Response(content=frame, media_type="image/jpeg", headers=headers)


@app.get("/api/status")
def status():
    """AI 模块加载状态 + 网络状态"""
    from modules.ai.edge_cloud_router import get_router
    router = get_router()
    # 主动检测网络连通性
    import socket
    try:
        socket.create_connection(("api.deepseek.com", 443), timeout=2)
        if router.offline_mode:
            router.offline_mode = False
    except Exception:
        router.offline_mode = True
    return {
        "status": "ok",
        "offline_mode": router.is_offline(),
        "cloud_latency": router.get_cloud_latency_stats(),
        "agents": {
            "safety": _check_agent("safety"),
            "interaction": _check_agent("interaction"),
            "environment": _check_agent("environment"),
        },
        "perception_available": _check_perception(),
    }


class AnalyzeRequest(BaseModel):
    trigger: str = "speech"
    gaze_state: str = "center"
    gaze_duration: float = 0.0
    gesture: str = ""
    gesture_confidence: float = 0.0
    speech_text: str = ""
    context_type: str = "user_input"


class InsightRequest(BaseModel):
    gaze_pattern: str = ""       # 最近视线模式描述
    gesture: str = ""            # 当前手势
    duration_sec: float = 0      # 当前偏离/专注持续时间
    attention: int = 100         # 注意力评分


@app.post("/api/drive/insight")
def drive_insight(req: InsightRequest):
    """LLM 主动观察：判断是否有值得说的话"""
    from modules.ai.deepseek_client import deepseek_client

    has_gesture = req.gaze_pattern and '手势' in req.gaze_pattern
    if has_gesture:
        prompt = f"""{req.gaze_pattern}。用轻松友好的语气简短确认(10字内)，像朋友一样。"""
    else:
        prompt = f"""你是驾驶伙伴，语气轻松友好像朋友。只观察驾驶员行为不编造路况。
驾驶员状态：观察: {req.gaze_pattern}，注意力: {req.attention}分。
就驾驶员行为说一句提醒或鼓励(15字内)。一切正常就回NONE。</"""

    try:
        r = deepseek_client.client.chat.completions.create(
            model="deepseek-chat",
            messages=[{"role": "system", "content": "你是驾驶伙伴，语气温和亲切。有手势时自然确认一下。其他情况观察驾驶员，值得说就15字内，否则回NONE。"},
                      {"role": "user", "content": prompt}],
            max_tokens=60, temperature=0.6
        )
        reply = r.choices[0].message.content.strip()
        if reply.upper() == "NONE" or len(reply) < 3:
            return {"status": "ok", "speak": False, "text": ""}
        return {"status": "ok", "speak": True, "text": reply}
    except Exception as e:
        return {"status": "error", "speak": False, "text": ""}


class DriveReportRequest(BaseModel):
    duration_min: float = 0
    distractions: int = 0
    severe: int = 0
    attention_score: int = 100
    avg_gaze: str = "center"


@app.post("/api/drive/report")
def drive_report(req: DriveReportRequest):
    """LLM 生成驾驶报告 + 疲劳趋势分析"""
    from modules.ai.deepseek_client import deepseek_client

    prompt = f"""你是驾驶行为分析师。根据以下数据生成简短报告（50字内）：

- 驾驶时长: {req.duration_min:.0f}分钟
- 分心次数: {req.distractions}次（严重{req.severe}次）
- 注意力评分: {req.attention_score}分
- 主要视线方向: {req.avg_gaze}

请输出两部分：
1. 驾驶总结（一句话）
2. 建议（一句话）

格式：总结|建议"""

    try:
        r = deepseek_client.client.chat.completions.create(
            model="deepseek-chat",
            messages=[
                {"role": "system", "content": "你是驾驶行为分析师，回答简洁实用。"},
                {"role": "user", "content": prompt}
            ],
            max_tokens=200, temperature=0.7
        )
        parts = r.choices[0].message.content.strip().split("|")
        return {
            "status": "ok",
            "summary": parts[0].strip() if len(parts) > 0 else "",
            "advice": parts[1].strip() if len(parts) > 1 else "",
            "route": "cloud"
        }
    except Exception as e:
        return {"status": "error", "message": f"生成失败: {str(e)[:100]}"}


# ───────────────────────────────────────────────────────────
#  天气 / 环境（C 岗：GPS 自动定位 + 天气 + 风险）
# ───────────────────────────────────────────────────────────

class LocationReport(BaseModel):
    lat: Optional[float] = None
    lon: Optional[float] = None
    city: Optional[str] = None
    source: str = "gps"


@app.post("/api/location")
def report_location(req: LocationReport):
    """上报车辆 GPS 位置（前端/移动端定位后调用）"""
    from modules.ai.location_store import get_location_store
    snap = get_location_store().update(
        lat=req.lat, lon=req.lon, city=req.city, source=req.source or "gps"
    )
    return {"status": "ok", "location": snap}


class EnvironmentRequest(BaseModel):
    city: Optional[str] = None
    lat: Optional[float] = None
    lon: Optional[float] = None


def _run_with_timeout(fn, timeout: float):
    """
    在独立线程中执行 fn，并用 future.result(timeout) 实现整体超时。
    兼容 Windows 事件循环；不依赖 asyncio.to_thread。
    """
    from concurrent.futures import ThreadPoolExecutor, TimeoutError as FutTimeout
    ex = ThreadPoolExecutor(max_workers=1)
    try:
        fut = ex.submit(fn)
        return fut.result(timeout=timeout)
    except FutTimeout:
        logger.warning(f"端点逻辑超时（>{timeout}s），返回兜底")
        raise
    finally:
        ex.shutdown(wait=False)


def _fallback_environment(city: str, lat, lon) -> dict:
    """环境/天气离线兜底（任何异常、超时都走这里）"""
    return {
        "weather": "unknown", "weather_icon": "unknown",
        "weather_emoji": "❓", "weather_desc": "天气数据不可用（离线）",
        "temperature": None, "humidity": None, "wind_speed": None,
        "visibility": None, "driving_context": "路况未知，请谨慎驾驶",
        "risk_score": 0.0, "alerts": [], "reasoning": "离线规则模式",
        "city": city or "未知", "lat": lat, "lon": lon,
        "location_source": "offline",
        "timestamp": __import__("datetime").datetime.now().isoformat(),
    }


@app.post("/api/environment")
def environment(req: EnvironmentRequest):
    """
    环境分析（天气 + 时间 + 风险）。
    支持 GPS 坐标（自动反查城市）或显式城市名。
    """
    from modules.ai.agents.environment_agent import EnvironmentAgent
    from modules.ai.location_store import get_location_store

    loc = get_location_store()
    lat = req.lat
    lon = req.lon
    if lat is None or lon is None:
        glat, glon = loc.get_coords()
        if glat is not None:
            lat, lon = glat, glon

    def _run():
        # 强制规则模式：避免无网/Key 无效时 LLM 构造卡死
        EnvironmentAgent._llm_disabled = True
        agent = EnvironmentAgent()
        return agent.analyze({"city": req.city, "lat": lat, "lon": lon})

    try:
        result = _run_with_timeout(_run, timeout=8.0)
    except Exception:
        result = _fallback_environment(req.city or loc.get_city(), lat, lon)

    if result.get("city") and not loc.get_city():
        loc.update(city=result["city"], source="gps_resolved")

    return {"status": "ok", "data": result}


@app.get("/api/weather")
def weather(lat: Optional[float] = None, lon: Optional[float] = None,
            city: Optional[str] = None):
    """
    天气快捷接口（GET，便于前端轮询）。
    """
    from modules.ai.agents.environment_agent import EnvironmentAgent
    from modules.ai.location_store import get_location_store

    if lat is None or lon is None:
        glat, glon = get_location_store().get_coords()
        lat, lon = glat, glon

    def _run():
        EnvironmentAgent._llm_disabled = True
        agent = EnvironmentAgent()
        return agent.analyze({"city": city, "lat": lat, "lon": lon})

    try:
        result = _run_with_timeout(_run, timeout=8.0)
    except Exception:
        result = _fallback_environment(city, lat, lon)
    return {"status": "ok", "data": result}


# ───────────────────────────────────────────────────────────
#  导航（C 岗：地图导航整合）
# ───────────────────────────────────────────────────────────

class NavigationRequest(BaseModel):
    destination: str
    lat: Optional[float] = None
    lon: Optional[float] = None


@app.post("/api/navigation/route")
def navigation_route(req: NavigationRequest):
    """根据当前 GPS 与目的地规划路线（sync + future 超时）"""
    from modules.ai.navigation_service import get_navigation_service
    from modules.ai.location_store import get_location_store

    destination = (req.destination or "").strip()
    if not destination:
        return {
            "success": False, "destination": "",
            "route_summary": "请提供目的地",
            "distance_km": 0, "duration_min": 0, "steps": [], "geometry": [],
            "source": "error",
        }

    lat, lon = req.lat, req.lon
    if lat is None or lon is None:
        lat, lon = get_location_store().get_coords()
    svc = get_navigation_service()

    def _run():
        return svc.plan(lat, lon, destination)

    try:
        result = _run_with_timeout(_run, timeout=8.0)
    except Exception:
        result = {
            "success": False, "destination": destination,
            "route_summary": "导航服务暂不可用，请检查网络连接",
            "distance_km": 0, "duration_min": 0, "steps": [], "geometry": [],
            "source": "error",
        }
    return result


# ───────────────────────────────────────────────────────────
#  语音 / 手势交互（B 岗：InteractionAgent）
# ───────────────────────────────────────────────────────────

class InteractionQuery(BaseModel):
    text: str = ""
    gesture: str = ""
    gesture_confidence: float = 0.0
    driver_risk: str = "safe"       # safe / distract / fatigue
    driver_fatigue: bool = False
    driver_distracted: bool = False


@app.post("/api/interaction/query")
def interaction_query(req: InteractionQuery):
    """
    交互理解：语音/手势 → 意图分类 + 安全拦截 + RAG。
    返回标准化结果并通过 WS 广播 interaction_result（供 AiDecisionPanel）。
    """
    from modules.ai.interaction_agent import InteractionAgent
    from modules.ai.edge_cloud_router import get_router

    agent = InteractionAgent()
    result = agent.analyze({
        "gesture": {"gesture": req.gesture, "confidence": req.gesture_confidence},
        "speech": {"text": req.text},
        "driver_state": {
            "risk": req.driver_risk,
            "fatigue": req.driver_fatigue,
            "distracted": req.driver_distracted,
        },
    })

    # 补充路由信息
    router = get_router()
    result["source"] = "interaction_agent"
    result["route"] = router.route({
        "trigger": "speech" if req.text else "gesture",
        "action_code": result.get("action_code", ""),
        "type": "user_input",
        "text": req.text,
    })

    # 广播给前端 / 移动端
    try:
        asyncio.run_coroutine_threadsafe(
            ws_manager.broadcast({"type": "interaction_result", "data": result}),
            _loop,
        )
    except Exception:
        pass

    return {"status": "ok", "result": result}


# 保存事件循环引用，便于在线程中调度 WS 广播
_loop = None


@app.post("/api/analyze")
async def analyze(req: AnalyzeRequest):
    """AI 分析：传入多模态数据，返回决策结果"""
    from modules.ai.deepseek_client import MultimodalInput
    from modules.ai.edge_cloud_router import get_router
    from modules.ai.local_decision_engine import decide_locally
    from modules.ai.fallback_handler import handle_fallback
    from modules.ai.langgraph_orchestrator import Orchestrator
    import time

    router = get_router()
    orchestrator = Orchestrator()

    multimodal_input = MultimodalInput(
        gaze_data={"state": req.gaze_state, "duration": req.gaze_duration},
        gesture_data={"gesture": req.gesture, "confidence": req.gesture_confidence},
        speech_data={"text": req.speech_text, "intent": "command" if req.speech_text else ""},
        timestamp=time.time(), duration=0.1,
        context={"type": req.context_type, "trigger": req.trigger},
    )

    route = router.route({"trigger": req.trigger, "type": req.context_type, "text": req.speech_text})

    if route == "local":
        result = decide_locally({
            "trigger": req.trigger,
            "data": {"state": req.gaze_state, "duration": req.gaze_duration,
                     "gesture": req.gesture, "confidence": req.gesture_confidence,
                     "text": req.speech_text}
        })
    elif router.is_offline():
        result = handle_fallback({"action_code": "", "text": req.speech_text})
    else:
        result = orchestrator.process(multimodal_input)

    # 若包含语音/手势输入，额外由 InteractionAgent 产出标准化交互结果，
    # 并广播 interaction_result（供 AiDecisionPanel / 移动端渲染）
    interaction_result = None
    if req.speech_text or req.gesture:
        try:
            from modules.ai.interaction_agent import InteractionAgent
            agent = InteractionAgent()
            interaction_result = agent.analyze({
                "gesture": {"gesture": req.gesture,
                            "confidence": req.gesture_confidence},
                "speech": {"text": req.speech_text},
                "driver_state": {
                    "risk": "safe" if route == "local" else "distract",
                    "fatigue": False, "distracted": route != "local",
                },
            })
            interaction_result["route"] = route
        except Exception as e:
            logger.warning(f"交互分析失败: {e}")

    await ws_manager.broadcast({"type": "ai_decision", "data": result})
    await ws_manager.broadcast({"type": "driver_state", "data": {
        "gaze": req.gaze_state, "gesture": req.gesture,
        "speech": req.speech_text, "route": route,
    }})
    if interaction_result:
        await ws_manager.broadcast({"type": "interaction_result",
                                    "data": interaction_result})

    return {"status": "ok", "route": route, "offline": router.is_offline(),
            "result": result, "interaction_result": interaction_result}


# ── DashboardView 聚合端点（让前端一次拿全所有数据，仪表盘不卡死）──
@app.get("/api/dashboard/state")
def dashboard_state(need: str = "all"):
    """
    返回仪表盘所有需要的状态：
    - environment: 当前位置+天气+驾驶建议
    - driver_state: 摄像头感知的视线/手势/告警
    - modules: 各 AI 模块加载状态
    - offline: 是否离线
    """
    from modules.ai.location_store import get_location_store
    from modules.ai.edge_cloud_router import get_router

    result = {"status": "ok", "ts": time.time()}

    if need in ("all", "environment"):
        # 环境：默认北京（loc 为空时）
        loc = get_location_store()
        lat, lon = loc.get_coords()
        if lat is None or lon is None:
            lat, lon = 39.9042, 116.4074
        try:
            from modules.ai.agents.environment_agent import EnvironmentAgent
            EnvironmentAgent._llm_disabled = True
            agent = EnvironmentAgent()
            env = agent.analyze({"lat": lat, "lon": lon})
            result["environment"] = env
        except Exception as e:
            result["environment"] = _fallback_environment(loc.get_city() or "北京", lat, lon)

    if need in ("all", "driver_state"):
        # 摄像头引擎状态
        try:
            from app.camera import get_state
            state = get_state()
            result["driver_state"] = state or {
                "gaze": "center", "gesture": "", "action_code": "normal",
                "alert": "", "severity": "normal", "duration": 0,
                "confidence": 0.8, "gesture_hint": "",
            }
        except Exception:
            result["driver_state"] = {
                "gaze": "center", "gesture": "", "action_code": "normal",
                "alert": "", "severity": "normal", "duration": 0,
                "confidence": 0.0, "gesture_hint": "",
            }

    if need in ("all", "modules"):
        router = get_router()
        result["offline"] = router.is_offline()
        result["modules"] = {
            "safety": _check_agent("safety"),
            "interaction": _check_agent("interaction"),
            "environment": _check_agent("environment"),
            "perception": _check_perception(),
        }

    return result


# ── 语音处理端点（让 VoicePanel 真正能工作）──
class VoiceRequest(BaseModel):
    text: str = ""


@app.post("/api/voice/process")
def voice_process(req: VoiceRequest):
    """
    接收用户语音文本 → 分析意图 → 返回动作+回复+TTS 文本
    工作链路：
    1. 本地关键词匹配（快）→ 直接执行（如打开空调）
    2. 调 InteractionAgent（智能）→ LLM 理解
    3. 兜底：固定回复 + 调 RAG 知识库
    """
    text = (req.text or "").strip()
    if not text:
        return {
            "status": "error", "reply": "请告诉我您要做什么",
            "action_code": "", "tts_text": ""
        }

    reply = ""
    action_code = ""
    route = "local"

    # 1. 本地关键词匹配
    from modules.ai.local_decision_engine import decide_locally
    local = decide_locally({"trigger": "speech", "data": {"text": text}})

    if local and local.get("action_code") and local.get("action_code") != "unknown":
        action_code = local.get("action_code")
        reply = local.get("recommendation_text") or "已执行"
        route = "local"
    else:
        # 2. 调 InteractionAgent（需 LLM 时）
        try:
            from modules.ai.agents.interaction_agent import InteractionAgent
            agent = InteractionAgent()
            result = agent.analyze({
                "gesture": {"gesture": "", "confidence": 0},
                "speech": {"text": text, "intent": "", "emotion": "neutral"},
                "driver_state": {"risk": "safe", "fatigue": False, "distracted": False},
            })
            action_code = result.get("action_code", "unknown")
            reply = result.get("recommendation_text", "已理解您的指令")
            route = "interaction"
        except Exception as e:
            # 3. 兜底：用 RAG 知识库
            try:
                from modules.ai.vehicle_knowledge_base import retrieve_knowledge
                r = retrieve_knowledge(text, top_k=2)
                docs = r.get("docs", [])
                if docs:
                    reply = docs[0].get("content", "已收到")[:100]
                else:
                    reply = "已收到您的指令"
            except Exception:
                reply = "已收到您的指令"

    return {
        "status": "ok",
        "reply": reply,
        "action_code": action_code,
        "tts_text": reply,
        "route": route,
    }


@app.get("/api/voice/state")
def voice_state():
    """语音模块加载状态"""
    whisper = False
    tts = True  # edge-tts 边服务，无加载状态
    try:
        from modules.audio.speech_recognizer import transcribe
        whisper = True
    except Exception:
        pass
    return {
        "status": "ok",
        "modules": {"whisper": whisper, "tts": tts},
        "active_listening": False,
    }


@app.websocket("/ws/{client_id}")
async def websocket_endpoint(websocket: WebSocket, client_id: str):
    await ws_manager.connect(websocket, client_id)
    try:
        while True:
            await websocket.receive_text()
    except WebSocketDisconnect:
        ws_manager.disconnect(client_id)


def _check_agent(name: str) -> bool:
    try:
        if name == "safety":
            from modules.ai.agents.safety_agent import SafetyAgent; SafetyAgent()
        elif name == "interaction":
            from modules.ai.agents.interaction_agent import InteractionAgent; InteractionAgent()
        elif name == "environment":
            from modules.ai.agents.environment_agent import EnvironmentAgent; EnvironmentAgent()
        return True
    except Exception:
        return False


def _check_perception() -> bool:
    try:
        import cv2, dlib, whisper
        return True
    except ImportError:
        return False


if __name__ == "__main__":
    import uvicorn
    uvicorn.run(app, host="0.0.0.0", port=8000)
