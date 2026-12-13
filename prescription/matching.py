"""Stage 3: conservative fuzzy lookup with explicit abstention."""

import math
import re
from prescription.reference import normalize_name

MATCH_THRESHOLD = 90.0  # RapidFuzz full-string similarity, 0–100; not an OCR probability.
MIN_MATCH_MARGIN = 5.0
SHORT_NAME_LENGTH = 3  # Short names require exact normalized spelling.


class MedicineMatcher:
    def __init__(self, reference, threshold=MATCH_THRESHOLD, margin=MIN_MATCH_MARGIN):
        if not math.isfinite(threshold) or not 0 <= threshold <= 100:
            raise ValueError("Match threshold must be between 0 and 100.")
        if not math.isfinite(margin) or not 0 <= margin <= 100:
            raise ValueError("Match margin must be between 0 and 100.")
        self.threshold = threshold
        self.margin = margin
        self.names = {normalize_name(row["medicine_name"]): row["medicine_name"] for row in reference}

    def match(self, raw_text):
        if not isinstance(raw_text, str):
            raise ValueError("The recognizer must return text.")
        query = normalize_name(raw_text)
        result = {"status": "unreadable", "medicine_name": None, "similarity": None}
        if not query or len(query) > 120 or not self.names:
            return {**result, "reason": "empty_or_invalid_reading"}
        if query in self.names:
            return {"status": "matched", "medicine_name": self.names[query], "similarity": 100.0, "reason": "exact_reference_match"}
        if len(query) <= SHORT_NAME_LENGTH or not any(char.isalpha() for char in query):
            return {**result, "reason": "insufficient_text"}
        try:
            from rapidfuzz import fuzz, process
        except ImportError as exc:
            raise RuntimeError("Install rapidfuzz from requirements.txt, then restart the app.") from exc
        choices = process.extract(query, list(self.names), scorer=fuzz.ratio, limit=2)
        if not choices or choices[0][1] < self.threshold:
            return {**result, "reason": "below_similarity_threshold"}
        best, score, _ = choices[0]
        if re.findall(r"\d+", query) != re.findall(r"\d+", best):
            return {**result, "reason": "different_digits"}
        if len(choices) > 1 and score - choices[1][1] < self.margin:
            return {**result, "reason": "ambiguous_reference_match"}
        if len(best) <= SHORT_NAME_LENGTH:
            return {**result, "reason": "short_name_requires_exact_match"}
        return {"status": "matched", "medicine_name": self.names[best], "similarity": float(score), "reason": "fuzzy_reference_match"}
