"""
面部追踪器 — 优先 MediaPipe（468点），降级到 OpenCV Haar Cascade（人脸框）

- MediaPipe 0.10.30+ 使用 Tasks API
- 若 mediapipe 不可用/ABI 兼容/模型加载失败 → 自动降级到 OpenCV
  Haar Cascade（只检测人脸框），保证摄像头画面正常出来
"""
import cv2
import numpy as np
import os
import logging

logger = logging.getLogger(__name__)

# ── MediaPipe 可选导入（缺包/不兼容时降级 OpenCV）──
try:
    import mediapipe as mp
    from mediapipe.tasks import python as mp_tasks
    from mediapipe.tasks.python import vision

    _BaseOptions = mp_tasks.BaseOptions
    _FaceLandmarker = vision.FaceLandmarker
    _FaceLandmarkerOptions = vision.FaceLandmarkerOptions
    _RunningMode = vision.RunningMode
    _MP_AVAILABLE = True
except Exception as e:  # ImportError / OSError / ctypes 兼容问题
    logger.warning(f"mediapipe 不可用 → 降级到 OpenCV Haar Cascade: {e}")
    _MP_AVAILABLE = False
    mp = None
    _BaseOptions = _FaceLandmarker = _FaceLandmarkerOptions = _RunningMode = None

# 模型路径
_MODEL_PATH = os.path.join(
    os.path.dirname(os.path.abspath(__file__)),
    "face_landmarker_v2_with_blendshapes.task"
)


class FaceTracker:
    """面部追踪 — MediaPipe 优先，OpenCV 兜底"""

    def __init__(self):
        self.face_landmarks = None
        self._img_h = 0
        self._img_w = 0
        self._timestamp = 0
        self._mode = "noop"          # mediapipe / opencv / noop
        self._face_box = None        # OpenCV 模式: (x, y, w, h)
        self._pseudo_norm = None     # OpenCV 模式: 归一化伪 landmarks {idx: (x, y)}

        # 1. 尝试 MediaPipe
        self.landmarker = None
        if _MP_AVAILABLE and os.path.exists(_MODEL_PATH):
            try:
                options = _FaceLandmarkerOptions(
                    base_options=_BaseOptions(model_asset_path=_MODEL_PATH),
                    running_mode=_RunningMode.VIDEO,
                    num_faces=1,
                    output_face_blendshapes=True,
                )
                self.landmarker = _FaceLandmarker.create_from_options(options)
                self._mode = "mediapipe"
                logger.info("FaceTracker: ✅ MediaPipe（468点精确追踪）")
                return
            except Exception as e:
                logger.warning(f"FaceLandmarker 初始化失败 → 降级: {e}")
                self.landmarker = None
        else:
            if not _MP_AVAILABLE:
                logger.info("mediapipe 未安装，直接走 OpenCV 降级模式")
            else:
                logger.warning(f"模型文件不存在: {_MODEL_PATH}")

        # 2. 降级到 OpenCV Haar Cascade
        cascade_path = cv2.data.haarcascades + "haarcascade_frontalface_default.xml"
        if os.path.exists(cascade_path):
            haar = cv2.CascadeClassifier(cascade_path)
            if not haar.empty():
                self._haar = haar
                self._mode = "opencv"
                logger.info("FaceTracker: ⚡ OpenCV Haar Cascade 降级模式（人脸框 + 简化 gaze）")
                return

        # 3. 全部不可用：no-op（gaze 固定 center，不画 landmarks）
        self._mode = "noop"
        logger.warning("FaceTracker: ❌ 全部不可用，进入 no-op 模式")

    def refresh(self, frame):
        """处理一帧，更新面部状态"""
        self._img_h, self._img_w = frame.shape[:2]
        self._timestamp += 1

        if self._mode == "mediapipe" and self.landmarker is not None:
            rgb = cv2.cvtColor(frame, cv2.COLOR_BGR2RGB)
            mp_image = mp.Image(image_format=mp.ImageFormat.SRGB, data=rgb)
            try:
                result = self.landmarker.detect_for_video(mp_image, self._timestamp)
            except Exception as e:
                logger.debug(f"MediaPipe detect 失败: {e}")
                self.face_landmarks = None
                return
            if result.face_landmarks:
                self.face_landmarks = result.face_landmarks[0]
            else:
                self.face_landmarks = None
            return

        if self._mode == "opencv":
            gray = cv2.cvtColor(frame, cv2.COLOR_BGR2GRAY)
            faces = self._haar.detectMultiScale(gray, scaleFactor=1.2, minNeighbors=5, minSize=(60, 60))
            if len(faces) == 0:
                self._face_box = None
                self._pseudo_norm = None
                self.face_landmarks = None
                return
            x, y, w, h = max(faces, key=lambda f: f[2] * f[3])
            self._face_box = (x, y, w, h)
            # 构造 8 个伪 landmarks（归一化坐标，兼容现有 API）
            # 33=左眼角, 133=右眼角, 1=鼻尖, 152=下巴, 61=左嘴角, 291=右嘴角
            # 468=左虹膜, 473=右虹膜
            self._pseudo_norm = {
                33:  (x + w * 0.30, y + h * 0.40),
                133: (x + w * 0.70, y + h * 0.40),
                1:   (x + w * 0.50, y + h * 0.55),
                152: (x + w * 0.50, y + h * 0.85),
                61:  (x + w * 0.40, y + h * 0.70),
                291: (x + w * 0.60, y + h * 0.70),
                468: (x + w * 0.40, y + h * 0.42),
                473: (x + w * 0.60, y + h * 0.42),
            }
            # face_landmarks 是 None（表明不是 mediapipe），但下游用 is_face_detected() 区分
            self.face_landmarks = None
            return

        # noop
        self.face_landmarks = None
        self._face_box = None
        self._pseudo_norm = None

    def is_face_detected(self) -> bool:
        if self._mode == "mediapipe":
            return self.face_landmarks is not None
        if self._mode == "opencv":
            return self._face_box is not None
        return False

    def _lm(self, idx: int, attr: str = "x") -> float:
        """取一个 landmark 的 x/y（归一化 0~1）"""
        if self._mode == "mediapipe" and self.face_landmarks is not None:
            return getattr(self.face_landmarks[idx], attr)
        if self._mode == "opencv" and self._pseudo_norm is not None:
            x, y = self._pseudo_norm[idx]
            return x / self._img_w if attr == "x" else y / self._img_h
        return 0.0

    @property
    def pupils_located(self) -> bool:
        return self.face_landmarks is not None

    # ── 眼动 ──

    def horizontal_ratio(self) -> float:
        """视线水平比例 -1(左) ~ 0(中) ~ 1(右)"""
        if not self.is_face_detected():
            return 0.0
        left_corner = self._lm(33, "x")
        right_corner = self._lm(133, "x")
        iris = self._lm(468, "x")
        eye_width = right_corner - left_corner
        if eye_width == 0:
            return 0.0
        return (iris - left_corner) / eye_width - 0.5

    def is_center(self) -> bool:
        return abs(self.horizontal_ratio()) < 0.08

    def is_right(self) -> bool:
        return self.horizontal_ratio() > 0.08

    def is_left(self) -> bool:
        return self.horizontal_ratio() < -0.08

    # 眨眼追踪 — 自适应基线
    _blink_count = 0
    _blink_closed = False
    _ear_history = []
    _ear_baseline = None           # 用户睁眼时的 EAR 基线
    _baseline_samples = []

    BLINK_RATIO = 0.55             # 低于基线 55% = 闭眼
    CALIBRATION_FRAMES = 60        # 前 60 帧搜集基线

    def is_blinking(self) -> bool:
        """自适应眨眼检测 — MediaPipe 模式用 EAR；OpenCV 模式无眼关键点，跳过"""
        if not self.is_face_detected():
            return self._blink_closed
        if self._mode == "opencv":
            # OpenCV Haar 无人眼关键点，跳过眨眼检测
            return False

        left_ear = abs(self._lm(159, "y") - self._lm(145, "y")) / max(abs(self._lm(33, "x") - self._lm(133, "x")), 0.001)
        right_ear = abs(self._lm(386, "y") - self._lm(374, "y")) / max(abs(self._lm(362, "x") - self._lm(263, "x")), 0.001)
        ear = (left_ear + right_ear) / 2.0

        self._ear_history.append(ear)
        if len(self._ear_history) > 5:
            self._ear_history.pop(0)

        # 前 60 帧搜集睁眼基线（取中位数，排除闭眼异常值）
        if self._ear_baseline is None:
            self._baseline_samples.append(ear)
            if len(self._baseline_samples) >= self.CALIBRATION_FRAMES:
                # 取中位数（抗异常值干扰）
                sorted_vals = sorted(self._baseline_samples)
                self._ear_baseline = sorted_vals[len(sorted_vals) // 2]
            return False  # 校准中，不判断

        # 低于基线 40% = 闭眼
        threshold = self._ear_baseline * self.BLINK_RATIO
        closed = ear < threshold

        if closed and not self._blink_closed:
            self._blink_closed = True
            self._blink_count += 1
        elif not closed and self._blink_closed:
            self._blink_closed = False

        return self._blink_closed

    @property
    def perclos(self) -> float:
        return 1.0 if self._blink_closed else 0.0

    @property
    def blink_count(self) -> int:
        return self._blink_count

    @property
    def ear(self) -> float:
        if self._ear_history:
            return round(sum(self._ear_history) / len(self._ear_history), 4)
        return 0.0

    @property
    def ear_threshold(self) -> float:
        if self._ear_baseline:
            return round(self._ear_baseline * self.BLINK_RATIO, 4)
        return 0.0

    # ── 头部姿态 ──

    def head_pose(self) -> dict:
        """返回头部姿态角度"""
        if not self.is_face_detected():
            return {"pitch": 0, "yaw": 0, "roll": 0}

        # OpenCV 模式：人脸框水平位置近似为 yaw（简单但够演示）
        if self._mode == "opencv" and self._face_box is not None:
            x, y, w, h = self._face_box
            cx = x + w / 2
            norm_x = (cx - self._img_w / 2) / (self._img_w / 2)  # -1~1
            yaw = -norm_x * 30  # 人脸在左 → 偏右看
            return {"pitch": 0, "yaw": round(yaw, 1), "roll": 0}

        # MediaPipe 模式：完整 PnP
        try:
            img_points = np.array([
                [self._lm(1, "x") * self._img_w, self._lm(1, "y") * self._img_h],
                [self._lm(152, "x") * self._img_w, self._lm(152, "y") * self._img_h],
                [self._lm(33, "x") * self._img_w, self._lm(33, "y") * self._img_h],
                [self._lm(133, "x") * self._img_w, self._lm(133, "y") * self._img_h],
                [self._lm(61, "x") * self._img_w, self._lm(61, "y") * self._img_h],
                [self._lm(291, "x") * self._img_w, self._lm(291, "y") * self._img_h],
            ], dtype=np.float32)

            model_points = np.array([
                [0.0, 0.0, 0.0],
                [0.0, -63.6, -12.5],
                [-43.3, 32.7, -26.0],
                [43.3, 32.7, -26.0],
                [-30.0, -20.0, -20.0],
                [30.0, -20.0, -20.0],
            ], dtype=np.float32)

            focal = self._img_w
            center = (self._img_w / 2, self._img_h / 2)
            cam_matrix = np.array([[focal, 0, center[0]],
                                    [0, focal, center[1]],
                                    [0, 0, 1]], dtype=np.float32)

            success, rvec, _ = cv2.solvePnP(
                model_points, img_points, cam_matrix, np.zeros((4, 1)),
                flags=cv2.SOLVEPNP_ITERATIVE
            )

            if not success:
                return {"pitch": 0, "yaw": 0, "roll": 0}

            rmat, _ = cv2.Rodrigues(rvec)
            sy = np.sqrt(rmat[0, 0] ** 2 + rmat[1, 0] ** 2)
            pitch = np.degrees(np.arctan2(-rmat[2, 0], sy))
            yaw = np.degrees(np.arctan2(rmat[1, 0], rmat[0, 0]))
            roll = np.degrees(np.arctan2(rmat[2, 1], rmat[2, 2]))
            return {"pitch": round(pitch, 1), "yaw": round(yaw, 1), "roll": round(roll, 1)}
        except Exception:
            return {"pitch": 0, "yaw": 0, "roll": 0}

    _gaze_history = []  # 平滑防抖

    @property
    def gaze_state(self) -> str:
        if not self.is_face_detected():
            return "center"

        # 头部 yaw 角
        head = self.head_pose()
        yaw = head.get("yaw", 0)

        if yaw > 10:
            raw = "right"
        elif yaw < -10:
            raw = "left"
        else:
            # 虹膜位置
            ratio = self.horizontal_ratio()
            if ratio > 0.13:
                raw = "right"
            elif ratio < -0.13:
                raw = "left"
            else:
                raw = "center"

        # 平滑：最近 5 帧中占多数的状态
        self._gaze_history.append(raw)
        if len(self._gaze_history) > 8:
            self._gaze_history.pop(0)
        # 取最近 5 帧中频率最高的状态
        recent = self._gaze_history[-5:]
        best = max(set(recent), key=recent.count)
        if recent.count(best) >= 3:
            return best
        return "center"
