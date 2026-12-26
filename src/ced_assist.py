# SPDX-License-Identifier: MPL-2.0
"""Offline CED-Tiny evidence and V2 corrections for INA selections."""
from __future__ import annotations

import hashlib
import json
import math
from pathlib import Path
from typing import Callable, NamedTuple, Sequence

from .bilisegment_core import PCM_RATE, MusicSegment, SegmentDependencyError, sec_to_timestamp


MODEL_DIR = Path(__file__).resolve().parents[1] / "models" / "ced-tiny"
WEIGHTS_SHA256 = "3890f227660be71886ff48633d11a731993e0206db8a486781412c28a0873435"
LABELS_SHA256 = "3a060c57c28b8138cf66bbab2c0dcab79f07c871b600f52a06f2652bf3cad2bd"


class Scores(NamedTuple):
    speech: float
    music: float
    singing: float


def _bridge_song(scores: Sequence[Scores], start: float, end: float) -> bool:
    if not 0 < round(end - start, 3) <= 30 or end > len(scores):
        return False
    # Each score belongs to its centre i + 0.5. Do not borrow evidence
    # from the singing on either side of a break.
    gap = scores[math.ceil(start - 0.5):math.ceil(end - 0.5)]
    hits = interruption = 0
    for s in gap:
        if s.music >= 0.5 and s.singing >= 0.015 and s.speech < 0.25:
            hits += 1
        interruption = interruption + 1 if s.speech >= 0.5 or s.music < 0.1 else 0
        if interruption >= 3:
            return False
    return bool(gap) and hits >= 0.7 * len(gap)


def _backtrack(scores: Sequence[Scores], boundary: float, accept: Callable[[Scores], bool]) -> float:
    # Only the continuous prefix immediately before this boundary counts.
    i = math.ceil(boundary - 0.5) - 1
    result = boundary
    while 0 <= i < len(scores) and i + 1 > boundary - 8 and accept(scores[i]):
        result = max(boundary - 8, float(i))
        i -= 1
    return result


def correct_segments(baseline: Sequence[MusicSegment], scores: Sequence[Scores],
                     *, final_min_seconds: int = 0) -> list[MusicSegment]:
    """V2 corrects final, padded INA clips. Never repad or create a new song."""
    if not scores:
        raise SegmentDependencyError("CED-Tiny 未获得有效音频，未更改草稿。")
    runs: list[tuple[float, float]] = []
    for clip in baseline:
        if runs and _bridge_song(scores, runs[-1][1], clip.start):
            runs[-1] = (runs[-1][0], clip.end)
        else:
            runs.append((clip.start, clip.end))

    corrected = []
    for index, (start, end) in enumerate(runs):
        intro = _backtrack(scores, start, lambda s: s.music >= 0.45 and s.speech <= 0.2)
        # A rejected gap must not be silently bridged by extending the intro.
        if start - intro >= 1 and (not index or intro > runs[index - 1][1]):
            start = intro
        tail = _backtrack(scores, end, lambda s: s.speech >= 0.5 and s.singing < 0.01)
        if end - tail >= 3 and round(tail - start, 3) > final_min_seconds:
            end = tail
        start, end = round(start, 3), round(end, 3)
        corrected.append(MusicSegment(index, start, end, sec_to_timestamp(start), sec_to_timestamp(end)))
    return corrected


class CedAssistant:
    """Score the same 16 kHz PCM blocks INA reads, keeping only three scores/s."""

    def __init__(self, progress: Callable[[float, float], None] | None = None):
        self.scores: list[Scores] = []
        self.progress = progress
        self.session = None

    def _load(self):
        import onnxruntime as ort

        weights = MODEL_DIR / "model.onnx"
        config = MODEL_DIR / "config.json"
        for path, expected in ((weights, WEIGHTS_SHA256), (config, LABELS_SHA256)):
            if hashlib.sha256(path.read_bytes()).hexdigest() != expected:
                raise ValueError(f"{path.name} 文件校验失败")
        labels = json.loads(config.read_text(encoding="utf-8"))["label2id"]
        self.indices = [labels[name] for name in ("Speech", "Music", "Singing")]
        options = ort.SessionOptions()
        options.intra_op_num_threads = 2
        options.inter_op_num_threads = 1
        self.session = ort.InferenceSession(str(weights), sess_options=options, providers=["CPUExecutionProvider"])

    def _predict(self, batch) -> list[Scores]:
        import numpy as np

        if self.session is None:
            self._load()
        output = self.session.run(None, {"waveform": batch})[0][:, self.indices]
        if output.shape != (len(batch), 3) or not np.isfinite(output).all():
            raise ValueError("模型返回了无效分数")
        return [Scores(*row) for row in output.tolist()]

    def scan(self, start: float, end: float, lead: float, chunk: bytes) -> None:
        try:
            import numpy as np

            if start != len(self.scores):
                raise ValueError("音频窗口不连续")
            count = math.ceil(end - start)
            width = 4 * PCM_RATE
            # A four-second view centred at i + 0.5; use real context at
            # internal seams and zero pad only at the ends of the recording.
            offset = round((lead - 1.5) * PCM_RATE)
            pcm = np.frombuffer(chunk, dtype="<i2")
            left = max(0, -offset)
            right = max(0, offset + (count - 1) * PCM_RATE + width - len(pcm))
            if left or right:
                pcm = np.pad(pcm, (left, right))
            windows = np.lib.stride_tricks.sliding_window_view(pcm[offset + left:], width)[::PCM_RATE]
            for i in range(0, count, 8):
                if self.progress and i % 32 == 0:
                    self.progress(start + i, end)
                batch = windows[i:min(i + 8, count)].astype(np.float32)
                batch /= 32768.0
                self.scores.extend(self._predict(batch))
        except Exception as exc:
            raise SegmentDependencyError(
                f"CED-Tiny 分析失败：{exc}。请检查 models/ced-tiny 和内置运行环境是否完整。"
            ) from exc

