"""Lazy, offline-only inference using the user's actual TrOCR checkpoint."""

import hashlib
import base64
import binascii
import importlib.util
import io
import threading

from prescription.artifacts import checkpoint_ready


def missing_dependencies():
    return [name for name in ("torch", "transformers", "PIL") if importlib.util.find_spec(name) is None]


class Recognizer:
    def __init__(self, model_path):
        self.model_path = model_path
        self.lock = threading.Lock()
        self.model = None
        self.processor = None
        self.digest = None

    def predict(self, encoded_image):
        if missing_dependencies():
            raise RuntimeError("Recognition libraries are not installed. Follow the setup instructions in README.md, then restart the app.")
        if not checkpoint_ready(self.model_path):
            raise RuntimeError("The recognition model is not installed. Restore a local checkpoint using README.md, then restart the app.")
        if not isinstance(encoded_image, str) or len(encoded_image) > 12_000_000:
            raise ValueError("Upload an image smaller than 8 MB.")
        try:
            raw = base64.b64decode(encoded_image, validate=True)
        except (ValueError, binascii.Error) as exc:
            raise ValueError("The image could not be read. Choose another image.") from exc

        from PIL import Image, ImageOps, UnidentifiedImageError
        import torch
        from transformers import TrOCRProcessor, VisionEncoderDecoderModel

        try:
            with Image.open(io.BytesIO(raw)) as original:
                if original.width * original.height > 16_000_000:
                    raise ValueError("Choose an image with fewer than 16 million pixels.")
                rgba = ImageOps.exif_transpose(original).convert("RGBA")
                image = Image.alpha_composite(Image.new("RGBA", rgba.size, "white"), rgba).convert("RGB")
        except (UnidentifiedImageError, OSError, Image.DecompressionBombError) as exc:
            raise ValueError("Use a valid PNG, JPEG or WebP image.") from exc
        prediction=self.predict_images([image])[0]
        png = io.BytesIO()
        image.save(png, format="PNG")
        return prediction, png.getvalue()

    def predict_images(self,images):
        """Bounded internal batches of already validated instruction crops."""
        import torch
        from transformers import TrOCRProcessor, VisionEncoderDecoderModel
        if not 1<=len(images)<=4:
            raise ValueError("Expected one to four crops")
        with self.lock:
            if self.model is None:
                weights=sorted(self.model_path.glob("*.safetensors"))
                if len(weights)!=1:
                    raise RuntimeError("Expected one installed safetensors checkpoint.")
                with weights[0].open("rb") as handle:
                    digest=hashlib.file_digest(handle,"sha256").hexdigest()
                self.processor = TrOCRProcessor.from_pretrained(str(self.model_path), local_files_only=True, use_fast=False)
                model = VisionEncoderDecoderModel.from_pretrained(str(self.model_path), local_files_only=True,use_safetensors=True)
                self.device = torch.device("cuda" if torch.cuda.is_available() else "cpu")
                self.model=model.to(self.device).eval()
                self.digest=digest
            pixels = self.processor(images=images, return_tensors="pt").pixel_values.to(self.device)
            with torch.inference_mode():
                generated = self.model.generate(pixels, max_new_tokens=32, num_beams=1, do_sample=False)
            return [t.strip() for t in self.processor.batch_decode(generated, skip_special_tokens=True)]
