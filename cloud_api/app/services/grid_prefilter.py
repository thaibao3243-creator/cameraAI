import time
from typing import List, Optional, Tuple

import cv2
import numpy as np

from ..schemas import ThreatLevel, VLMAnalysisOutput


class GridPreFilter:
    """
    Bộ tiền lọc phía Server (CPU < 50ms) trên ảnh lưới 3x2 trước khi gọi VLM:
    1. Phát hiện cam bị che / mờ đục / tối đen (CAMERA_TAMPERED) -> HIGH, không tốn VLM.
    2. Phát hiện lặp lại chu kỳ trong lưới (LOOP_REPLAY) -> HIGH, không tốn VLM.
    3. Phát hiện 6 khung hình đóng băng (FRAME_FROZEN) -> NONE hoặc HIGH nếu Edge báo.
    4. Kiểm tra chuyển động thực tế & dáng người (HOG) trong ROI -> Chặn cảnh trống (NONE), không tốn VLM.
    """

    def __init__(self):
        self.hog = cv2.HOGDescriptor()
        self.hog.setSVMDetector(cv2.HOGDescriptor_getDefaultPeopleDetector())

    @staticmethod
    def _split_grid_3x2(grid_img: np.ndarray) -> List[np.ndarray]:
        h, w = grid_img.shape[:2]
        cell_h = h // 2
        cell_w = w // 3
        cells = []
        for r in range(2):
            for c in range(3):
                cell = grid_img[r * cell_h : (r + 1) * cell_h, c * cell_w : (c + 1) * cell_w]
                # Cắt bỏ dải nhãn timestamp ở góc trên trái (45px) khi tính diff/tamper
                cells.append(cell)
        return cells

    @staticmethod
    def _build_roi_mask(w: int, h: int, roi_polygon: Optional[list]) -> Tuple[np.ndarray, float]:
        mask = np.zeros((h, w), dtype=np.uint8)
        if roi_polygon and isinstance(roi_polygon, list) and len(roi_polygon) >= 3:
            pts = np.array([[int(pt[0] * w), int(pt[1] * h)] for pt in roi_polygon], dtype=np.int32)
        else:
            pts = np.array([[0, 0], [w, 0], [w, h], [0, h]], dtype=np.int32)
        cv2.fillPoly(mask, [pts], 255)
        area = max(float(cv2.contourArea(pts)), 1.0)
        return mask, area

    def evaluate(
        self,
        image_bytes: bytes,
        roi_polygon: Optional[list] = None,
        context_note: Optional[str] = None,
    ) -> Tuple[bool, Optional[VLMAnalysisOutput], Optional[str], int]:
        """
        Trả về (should_call_vlm, prefilter_output, provider_used, latency_ms).
        """
        t0 = time.time()
        arr = np.frombuffer(image_bytes, dtype=np.uint8)
        grid_img = cv2.imdecode(arr, cv2.IMREAD_COLOR)
        if grid_img is None:
            return True, None, None, 0

        cells = self._split_grid_3x2(grid_img)
        grays = [cv2.cvtColor(c, cv2.COLOR_BGR2GRAY) for c in cells]

        # 1. Kiểm tra che cam / mờ đục trên đa số các ô (bỏ qua vùng nhãn góc trên trái)
        tampered_count = 0
        for g in grays:
            ch, cw = g.shape[:2]
            body = g[min(45, ch // 4) :, :]
            std_val = float(np.std(body))
            lap_var = float(cv2.Laplacian(body, cv2.CV_64F).var())
            dark_ratio = float(np.mean(body < 20))
            bright_ratio = float(np.mean(body > 240))
            if std_val < 12.0 or lap_var < 15.0 or dark_ratio > 0.85 or bright_ratio > 0.85:
                tampered_count += 1

        if tampered_count >= 4:
            ms = int((time.time() - t0) * 1000)
            return (
                False,
                VLMAnalysisOutput(
                    has_human=False,
                    object_types=["obstruction"],
                    trajectory="camera_tampered",
                    action_description="Server Pre-filter: Phát hiện ống kính camera bị che khuất, tối đen hoặc mất nét bất thường.",
                    threat_level=ThreatLevel.HIGH,
                    is_false_alarm=False,
                    false_alarm_reason=None,
                    confidence=0.95,
                ),
                "server-prefilter/tamper",
                ms,
            )

        # 2. Tính sai khác giữa các ô liên tiếp (trên toàn ô & trong ROI)
        ch, cw = grays[0].shape[:2]
        roi_mask, roi_area = self._build_roi_mask(cw, ch, roi_polygon)

        pair_diffs = []
        roi_changed_ratios = []
        for i in range(1, len(grays)):
            prev_g = grays[i - 1].copy()
            curr_g = grays[i].copy()
            # Che vùng nhãn timestamp góc trên trái [1]..[6] để không tính nhầm chữ timestamp thành chuyển động
            prev_g[: min(45, ch // 4), : min(220, cw // 2)] = 0
            curr_g[: min(45, ch // 4), : min(220, cw // 2)] = 0

            diff_full = cv2.absdiff(curr_g, prev_g)
            pair_diffs.append(float(np.mean(diff_full)))

            diff_roi = cv2.bitwise_and(diff_full, diff_full, mask=roi_mask)
            changed_pixels = float(np.count_nonzero(diff_roi > 22))
            roi_changed_ratios.append(changed_pixels / roi_area)

        avg_pair_diff = sum(pair_diffs) / max(len(pair_diffs), 1)
        max_roi_change = max(roi_changed_ratios) if roi_changed_ratios else 0.0

        # 3. Kiểm tra lặp lại chu kỳ trong lưới ([0]≈[3] và [1]≈[4] khi có chuyển động)
        if avg_pair_diff > 2.2:
            d03 = float(np.mean(cv2.absdiff(grays[0][45:, :], grays[3][45:, :])))
            d14 = float(np.mean(cv2.absdiff(grays[1][45:, :], grays[4][45:, :])))
            if d03 < 3.0 and d14 < 3.0:
                ms = int((time.time() - t0) * 1000)
                return (
                    False,
                    VLMAnalysisOutput(
                        has_human=False,
                        object_types=["replay_video"],
                        trajectory="loop_replay",
                        action_description="Server Pre-filter: Phát hiện chuỗi khung hình lặp lại chu kỳ bất thường (nghi ngờ giả mạo video).",
                        threat_level=ThreatLevel.HIGH,
                        is_false_alarm=False,
                        false_alarm_reason=None,
                        confidence=0.9,
                    ),
                    "server-prefilter/loop",
                    ms,
                )

        # 4. Kiểm tra đóng băng khung hình (6 ô giống hệt nhau, tính cả sai số nén JPEG)
        if avg_pair_diff < 1.8 and max_roi_change < 0.002:
            ms = int((time.time() - t0) * 1000)
            is_edge_frozen = context_note and "FRAME_FROZEN" in context_note
            return (
                False,
                VLMAnalysisOutput(
                    has_human=False,
                    object_types=["static_frame"],
                    trajectory="frozen",
                    action_description=(
                        "Server Pre-filter: Khung hình camera bị đóng băng / dí ảnh tĩnh kéo dài."
                        if is_edge_frozen
                        else "Server Pre-filter: 6 khung hình không có chuyển động thay đổi."
                    ),
                    threat_level=ThreatLevel.HIGH if is_edge_frozen else ThreatLevel.NONE,
                    is_false_alarm=not is_edge_frozen,
                    false_alarm_reason=None if is_edge_frozen else "static_no_change",
                    confidence=0.92,
                ),
                "server-prefilter/frozen",
                ms,
            )

        # 5. Nếu chuyển động trong ROI nhỏ, kiểm tra thêm bằng HOG phát hiện người trước khi loại
        if max_roi_change < 0.005:
            has_person = False
            for idx in (0, 2, 5):
                frame_roi = cv2.bitwise_and(cells[idx], cells[idx], mask=roi_mask)
                if cw >= 128 and ch >= 128:
                    rects, _ = self.hog.detectMultiScale(
                        frame_roi, winStride=(8, 8), padding=(8, 8), scale=1.08
                    )
                    if len(rects) > 0:
                        has_person = True
                        break
            if not has_person:
                ms = int((time.time() - t0) * 1000)
                return (
                    False,
                    VLMAnalysisOutput(
                        has_human=False,
                        object_types=[],
                        trajectory="no_significant_motion_in_roi",
                        action_description="Server Pre-filter: Không phát hiện chuyển động đáng kể hoặc người trong vùng ROI.",
                        threat_level=ThreatLevel.NONE,
                        is_false_alarm=True,
                        false_alarm_reason="no_motion_in_roi",
                        confidence=0.9,
                    ),
                    "server-prefilter/no-motion",
                    ms,
                )

        return True, None, None, int((time.time() - t0) * 1000)
