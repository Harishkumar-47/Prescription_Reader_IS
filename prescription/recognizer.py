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


def reached_limit(sequence, eos, limit=32):
    """Exclude the decoder start token, which can itself be an EOS token."""
    ends={eos} if isinstance(eos,int) else set(eos or [])
    return len(sequence)>limit and not ends.intersection(sequence[1:])


def decode_upload(encoded_image):
    """Validate a base64 upload and return a white-backed RGB PIL image.

    Shared trust-boundary check for every recognizer (local TrOCR and the
    optional hosted vision engine), so the same size and format limits apply.
    """
    if not isinstance(encoded_image, str) or len(encoded_image) > 12_000_000:
        raise ValueError("Upload an image smaller than 8 MB.")
    try:
        raw = base64.b64decode(encoded_image, validate=True)
    except (ValueError, binascii.Error) as exc:
        raise ValueError("The image could not be read. Choose another image.") from exc
    from PIL import Image, ImageOps, UnidentifiedImageError
    try:
        with Image.open(io.BytesIO(raw)) as original:
            if original.width * original.height > 16_000_000:
                raise ValueError("Choose an image with fewer than 16 million pixels.")
            rgba = ImageOps.exif_transpose(original).convert("RGBA")
            return Image.alpha_composite(Image.new("RGBA", rgba.size, "white"), rgba).convert("RGB")
    except (UnidentifiedImageError, OSError, Image.DecompressionBombError) as exc:
        raise ValueError("Use a valid PNG, JPEG or WebP image.") from exc


class Recognizer:
    def __init__(self, model_path):
        self.model_path = model_path
        self.lock = threading.Lock()
        self.model = None
        self.processor = None
        self.digest = None
        self.loading = False

    def load(self):
        """Load the configured checkpoint once, without a prescription crop."""
        with self.lock:
            if self.model is not None:
                return
            self.loading = True
            try:
                import torch
                from transformers import TrOCRProcessor, VisionEncoderDecoderModel

                weights = sorted(self.model_path.glob("*.safetensors"))
                if len(weights) != 1:
                    raise RuntimeError("Expected one installed safetensors checkpoint.")
                with weights[0].open("rb") as handle:
                    digest = hashlib.file_digest(handle, "sha256").hexdigest()
                processor = TrOCRProcessor.from_pretrained(str(self.model_path), local_files_only=True, use_fast=False)
                model = VisionEncoderDecoderModel.from_pretrained(str(self.model_path), local_files_only=True, use_safetensors=True)
                self.device = torch.device("cuda" if torch.cuda.is_available() else "cpu")
                self.processor = processor
                self.model = model.to(self.device).eval()
                self.digest = digest
            finally:
                self.loading = False

    def predict(self, encoded_image):
        return self.predict_checked(encoded_image)[:2]

    def predict_checked(self, encoded_image):
        if missing_dependencies():
            raise RuntimeError("Recognition libraries are not installed. Follow the setup instructions in README.md, then restart the app.")
        if not checkpoint_ready(self.model_path):
            raise RuntimeError("The recognition model is not installed. Restore a local checkpoint using README.md, then restart the app.")
        image = decode_upload(encoded_image)
        prediction,capped=self.predict_images([image],checked=True)[0]
        png = io.BytesIO()
        image.save(png, format="PNG")
        return prediction, png.getvalue(), capped

    def predict_images(self,images, *, alternatives=False, checked=False):
        """Bounded internal batches of already validated instruction crops."""
        if not 1<=len(images)<=4:
            raise ValueError("Expected one to four crops")
        self.load()
        import torch
        with self.lock:
            pixels = self.processor(images=images, return_tensors="pt").pixel_values.to(self.device)
            with torch.inference_mode():
                if alternatives:
                    return self.decode_hypotheses(pixels)
                generated = self.model.generate(pixels, max_new_tokens=32, num_beams=1, do_sample=False)
            texts=[t.strip() for t in self.processor.batch_decode(generated, skip_special_tokens=True)]
            if checked:
                eos=self.model.generation_config.eos_token_id
                return [(text,reached_limit(seq,eos)) for text,seq in zip(texts,generated.tolist())]
            return texts


    def decode_hypotheses(self,pixels):
        """Run greedy and three beams over a shared encoder pass for one crop."""
        from transformers.modeling_outputs import BaseModelOutput

        hidden=self.model.get_encoder()(pixels).last_hidden_state
        records=[]
        for beams in (1,3):
            output=self.model.generate(
                encoder_outputs=BaseModelOutput(last_hidden_state=hidden),
                max_new_tokens=32,num_beams=beams,num_return_sequences=beams,
                do_sample=False,return_dict_in_generate=True,output_scores=beams>1)
            texts=self.processor.batch_decode(output.sequences,skip_special_tokens=True)
            eos=self.model.generation_config.eos_token_id
            for i,(sequence,text) in enumerate(zip(output.sequences.tolist(),texts)):
                score=float(output.sequences_scores[i]) if beams>1 else None
                records.append(dict(text=text.strip(),method="greedy" if beams==1 else "beam",
                                    sequence_score=score,truncated=reached_limit(sequence,eos)))
        return records
