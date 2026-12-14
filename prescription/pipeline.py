"""Four separate stages: detect → read → match/abstain → local lookup."""


class PrescriptionPipeline:
    def __init__(self, detector, recognizer, matcher, store, verifier=None):
        self.detector = detector
        self.recognizer = recognizer
        self.matcher = matcher
        self.store = store
        self.verifier = verifier

    def detect(self, encoded_image):
        return self.detector.detect(encoded_image)

    def read_region(self, encoded_image, source="uploaded_image"):
        raw_text, png = self.recognizer.predict(encoded_image)
        match = self.matcher.match(raw_text)
        name = match["medicine_name"]
        if name is not None and self.verifier is not None:
            second_text, _ = self.verifier.predict(encoded_image)
            if self.matcher.match(second_text)["medicine_name"] != name:
                match = {"status": "unreadable", "medicine_name": None,
                         "similarity": None, "reason": "checkpoint_disagreement"}
                name = None
        information = self.store.lookup_information(name) if name is not None else None
        result = {
            "raw_text": raw_text, **match,
            "information": information,
            "information_message": "no information available" if information is None else None,
            "review_required": True,
        }
        if source == "handwriting_demo":
            return {"id": None, **result}
        record_id = self.store.record_prediction(raw_text, png, source, result=result)
        return {"id": record_id, **result}
