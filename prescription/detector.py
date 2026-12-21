"""Stage 1: optional YOLO medicine boxes or pretrained docTR text boxes."""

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

    def backend(self):
        if self.unavailable:
            return None
        backend,library=("yolo","ultralytics") if self.weights.is_file() else ("doctr","doctr")
        try:
            return backend if importlib.util.find_spec(library) is not None else None
        except (ImportError, ValueError):
            return None

    def state(self):
        backend=self.backend()
        if not backend:
            return {"mode":"manual","message":"Automatic detection is unavailable. Select a region manually."}
        subject="Text detection" if backend=="doctr" else "Medicine-region detection"
        return {"mode":"automatic_available","backend":backend,
                "message":subject+" is available. Review all proposed regions."}

    def detect(self, encoded_image):
        backend=self.backend()
        if not backend:
            return {"mode":"manual","regions":[],"message":self.state()["message"]}
        try:
            from PIL import Image, ImageOps
            if not isinstance(encoded_image, str) or len(encoded_image) > 12_000_000:
                raise ValueError("Choose an image smaller than 8 MB.")
            raw = base64.b64decode(encoded_image, validate=True)
            with Image.open(io.BytesIO(raw)) as original:
                if original.width * original.height > 16_000_000:
                    raise ValueError("Choose an image with fewer than 16 million pixels.")
                rgba = ImageOps.exif_transpose(original).convert("RGBA")
                image = Image.alpha_composite(Image.new("RGBA", rgba.size, "white"), rgba).convert("RGB")
            with self.lock:
                if backend=="doctr":
                    import numpy as np
                    if self.model is None:
                        from doctr.models import detection_predictor
                        self.model=detection_predictor(arch="db_resnet50",pretrained=True)
                    # docTR gives relative word coordinates plus a confidence.
                    words=self.model([np.asarray(image)])[0]["words"]
                    coordinates=text_lines([[x1*image.width,y1*image.height,x2*image.width,y2*image.height]
                                            for x1,y1,x2,y2,score in words
                                            if math.isfinite(score) and score>=DETECTION_THRESHOLD])
                else:
                    if self.model is None:
                        from ultralytics import YOLO
                        self.model = YOLO(str(self.weights))
                        names = self.model.names
                        values = list(names.values()) if isinstance(names, dict) else list(names)
                        if len(values) != 1 or values[0] not in {"medicine", "medicine_name"}:
                            raise ValueError("Detector must be trained for one medicine_name class.")
                    predictions = self.model.predict(image, conf=DETECTION_THRESHOLD, max_det=MAX_REGIONS+1, verbose=False)
                    coordinates=predictions[0].boxes.xyxy.cpu().tolist()
            boxes=[]
            for box in coordinates:
                if len(box) != 4 or not all(math.isfinite(value) for value in box):
                    continue
                x1, y1, x2, y2 = box
                x1, x2 = max(0, int(x1)), min(image.width, int(math.ceil(x2)))
                y1, y2 = max(0, int(y1)), min(image.height, int(math.ceil(y2)))
                if x2 > x1 and y2 > y1:
                    boxes.append({"x": x1, "y": y1, "w": x2-x1, "h": y2-y1})
            boxes.sort(key=lambda box: (box["y"], box["x"]))
            return {"mode":"automatic","backend":backend,"regions":boxes[:MAX_REGIONS],
                    "truncated":len(boxes)>MAX_REGIONS,
                    "message":"Review the text proposals. Some regions may be unrelated." if backend=="doctr"
                    else "Review the detected regions, then read each name."}
        except Exception:
            # A missing library, damaged checkpoint or failed detector must not break manual reading.
            self.unavailable = True
            return {"mode": "manual", "regions": [], "message": "Automatic detection is unavailable. Select one medicine name manually."}



def text_lines(words):
    """Join adjacent words on the same baseline without spanning column gaps."""
    valid=[b for b in words if all(math.isfinite(v) for v in b) and b[2]>b[0] and b[3]>b[1]]
    lines=[]
    for x,y,right,bottom in sorted(valid,key=lambda b:b[0]):
        height=bottom-y
        compatible=[]
        for row in lines:
            top,bound=row[1],row[3]
            overlap=min(bottom,bound)-max(y,top)
            separation=x-row[2]
            if overlap>=.65*min(height,bound-top) and -.3*height<=separation<=1.1*height:
                compatible.append(row)
        if len(compatible)==1:
            row=compatible[0]
            row[1]=min(row[1],y)
            row[2]=max(row[2],right)
            row[3]=max(row[3],bottom)
        else:
            lines.append([x,y,right,bottom])
    return lines
