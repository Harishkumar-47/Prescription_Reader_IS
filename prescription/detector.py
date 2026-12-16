"""Stage 1: optional, locally trained single-class medicine-region detector."""

import base64
import io
import importlib.util
import math
import threading
from pathlib import Path

DETECTION_THRESHOLD = 0.4
MAX_REGIONS = 50


class OptionalDetector:
    def __init__(self, weights):
        self.weights = Path(weights)
        self.model = None
        self.unavailable = False
        self.lock = threading.Lock()

    def state(self):
        if not self.weights.is_file():
            return {"mode": "manual", "message": "Select one medicine name at a time. Automatic detection weights are not installed."}
        if self.unavailable or importlib.util.find_spec("ultralytics") is None:
            return {"mode": "manual", "message": "Automatic detection is unavailable. Select one medicine name manually."}
        return {"mode": "automatic_available", "message": "Automatic medicine-region detection is available; every reading still needs review."}

    def detect(self, encoded_image):
        if not self.weights.is_file():
            return {"mode": "manual", "regions": [], "message": self.state()["message"]}
        try:
            from PIL import Image, ImageOps
            from ultralytics import YOLO
            if not isinstance(encoded_image, str) or len(encoded_image) > 12_000_000:
                raise ValueError("Choose an image smaller than 8 MB.")
            raw = base64.b64decode(encoded_image, validate=True)
            with Image.open(io.BytesIO(raw)) as original:
                if original.width * original.height > 16_000_000:
                    raise ValueError("Choose an image with fewer than 16 million pixels.")
                rgba = ImageOps.exif_transpose(original).convert("RGBA")
                image = Image.alpha_composite(Image.new("RGBA", rgba.size, "white"), rgba).convert("RGB")
            with self.lock:
                if self.model is None:
                    self.model = YOLO(str(self.weights))
                    names = self.model.names
                    values = list(names.values()) if isinstance(names, dict) else list(names)
                    if len(values) != 1 or values[0] not in {"medicine", "medicine_name"}:
                        self.model = None
                        raise ValueError("Detector must be trained for one medicine_name class.")
                predictions = self.model.predict(image, conf=DETECTION_THRESHOLD, max_det=MAX_REGIONS+1, verbose=False)
            boxes = []
            for box in predictions[0].boxes.xyxy.cpu().tolist():
                if len(box) != 4 or not all(math.isfinite(value) for value in box):
                    continue
                x1, y1, x2, y2 = box
                x1, x2 = max(0, int(x1)), min(image.width, int(math.ceil(x2)))
                y1, y2 = max(0, int(y1)), min(image.height, int(math.ceil(y2)))
                if x2 > x1 and y2 > y1:
                    boxes.append({"x": x1, "y": y1, "w": x2-x1, "h": y2-y1})
            boxes.sort(key=lambda box: (box["y"], box["x"]))
            return {"mode": "automatic", "regions": boxes[:MAX_REGIONS], "truncated":len(boxes)>MAX_REGIONS, "message": "Review the detected regions, then read each name."}
        except Exception:
            # A missing library, damaged checkpoint or failed detector must not break manual reading.
            self.unavailable = True
            return {"mode": "manual", "regions": [], "message": "Automatic detection is unavailable. Select one medicine name manually."}
