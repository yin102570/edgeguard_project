"""摄像头引擎 — 采集 + HUD + 状态推送

说明：在「本地摄像头 + 远程服务器」混合部署中，服务器端通常没有摄像头，
通过环境变量 CAMERA_ENABLED=0 可彻底跳过本引擎（cv2 也改为懒加载，
服务器即使不装 opencv/mediapipe 也能正常启动后端）。
"""
import os, time, logging, threading

logger = logging.getLogger(__name__)

_running = False
_thread = None
_frame = None
_state = {}
_show_landmarks = True
_lock = threading.Lock()


def set_landmarks(show: bool):
    global _show_landmarks
    _show_landmarks = show


def _loop(ws_manager):
    global _frame, _state

    import cv2, numpy as np
    from modules.vision.face_tracker import FaceTracker
    from modules.ai.local_decision_engine import decide_locally

    ft = FaceTracker()

    # 手势识别
    gesture_detector = None
    try:
        from modules.vision.hand_gesture import HandGestureDetector
        gesture_detector = HandGestureDetector()
        logger.info("手势识别器就绪")
    except Exception as e:
        logger.warning(f"手势未加载: {e}")

    cap = cv2.VideoCapture(0)
    if not cap.isOpened():
        logger.error("摄像头不可用")
        return

    logger.info("摄像头引擎启动")
    last_gaze, gaze_start = "center", time.time()
    back_to_center_at = 0
    fps_times = []

    while _running:
        ret, img = cap.read()
        if not ret:
            time.sleep(0.01); continue
        img = cv2.flip(img, 1)
        h, w = img.shape[:2]
        now = time.time()

        # 面部追踪
        ft.refresh(img)
        face_ok = ft.is_face_detected()
        gaze = ft.gaze_state if face_ok else "lost"
        blink = ft.is_blinking() if face_ok else False

        # 计时稳定：回正需持续1秒才清零，避免抖动重置
        if gaze != last_gaze:
            gaze_start = now
            last_gaze = gaze
        if gaze == "center":
            back_to_center_at = 0 if gaze != last_gaze else (back_to_center_at or now)
            if now - back_to_center_at < 1.0:
                dur = 0  # 还不够1秒，保持之前的状态
            else:
                dur = 0
        else:
            back_to_center_at = 0
            dur = now - gaze_start

        # ── 手势识别（每 3 帧一次）──
        gesture_name = ""
        gesture_conf = 0.0
        if gesture_detector:
            rgb = cv2.cvtColor(img, cv2.COLOR_BGR2RGB)
            gname, gconf = gesture_detector.process(rgb)
            if gname:
                gesture_name = gname
                gesture_conf = gconf

        # AI 决策
        trigger = "gesture" if gesture_name else "gaze"
        result = decide_locally({
            "trigger": trigger,
            "data": {"state": gaze, "duration": dur,
                     "gesture": gesture_name, "confidence": gesture_conf, "text": ""}
        })

        # ── 手势交互：告警确认/消除 ──
        gesture_hint = gesture_name  # 手势名即提示

        # ── 面部关键点（眼睛+鼻子，可开关）──
        if _show_landmarks and face_ok and ft.face_landmarks:
            lm = ft.face_landmarks
            for idx in [33, 133, 362, 263]:
                px, py = int(lm[idx].x * w), int(lm[idx].y * h)
                cv2.circle(img, (px, py), 3, (0, 255, 0), -1)
            px, py = int(lm[1].x * w), int(lm[1].y * h)
            cv2.circle(img, (px, py), 4, (0, 255, 255), -1)
            for idx in [468, 473]:
                px, py = int(lm[idx].x * w), int(lm[idx].y * h)
                cv2.circle(img, (px, py), 2, (255, 0, 255), -1)

        # HUD
        cv2.rectangle(img, (0, 0), (w, 60), (0, 0, 0), -1)
        cv2.putText(img, f"Gaze: {gaze}", (10, 25), cv2.FONT_HERSHEY_SIMPLEX, 0.7, (200, 200, 200), 2)
        cv2.putText(img, f"Action: {result.get('action_code','normal')}", (10, 50), cv2.FONT_HERSHEY_SIMPLEX, 0.5, (0, 255, 255), 1)
        if gesture_name:
            cv2.putText(img, f"Gesture: {gesture_name}", (w // 2, 25), cv2.FONT_HERSHEY_SIMPLEX, 0.6, (0, 255, 0), 2)
        if gesture_hint:
            cv2.putText(img, gesture_hint, (10, h - 70), cv2.FONT_HERSHEY_SIMPLEX, 0.6, (0, 255, 0), 2)
        if blink:
            cv2.putText(img, "BLINK", (w // 2, 50), cv2.FONT_HERSHEY_SIMPLEX, 0.6, (0, 255, 255), 2)

        # 告警条
        if result.get("alert"):
            cv2.rectangle(img, (0, h - 60), (w, h), (0, 0, 0), -1)
            cv2.putText(img, result["alert"], (20, h - 25), cv2.FONT_HERSHEY_SIMPLEX, 0.7, (0, 0, 255), 2)
            if int(now * 4) % 2:
                cv2.rectangle(img, (3, 3), (w - 3, h - 3), (0, 0, 255), 3)

        # FPS
        fps_times.append(now)
        if len(fps_times) > 30: fps_times.pop(0)
        fps = len(fps_times) / (fps_times[-1] - fps_times[0]) if len(fps_times) > 1 else 0
        cv2.putText(img, f"FPS:{fps:.0f}", (w - 80, 50), cv2.FONT_HERSHEY_SIMPLEX, 0.4, (150, 150, 150), 1)

        # 存状态
        with _lock:
            _, jpg = cv2.imencode('.jpg', img, [cv2.IMWRITE_JPEG_QUALITY, 70])
            _frame = jpg.tobytes()
            _state = {
                "gaze": gaze, "gesture": gesture_name,
                "gesture_hint": gesture_hint,
                "confidence": round(result.get("confidence", 0.8), 2),
                "action_code": result.get("action_code", "normal"),
                "alert": result.get("alert", ""), "severity": result.get("severity", "normal"),
                "duration": round(dur, 1),
            }

    cap.release()


def start(ws):
    global _running, _thread
    if os.getenv("CAMERA_ENABLED", "1") == "0":
        logger.info("CAMERA_ENABLED=0，跳过服务器端摄像头引擎（使用本地 app.py 推流）")
        return
    if _running: return
    _running = True
    _thread = threading.Thread(target=_loop, args=(ws,), daemon=True)
    _thread.start()


def stop():
    global _running
    _running = False


def get_frame():
    with _lock:
        return _frame


def get_state():
    with _lock:
        return dict(_state) if _state else None
