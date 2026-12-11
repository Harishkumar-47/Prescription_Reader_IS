import re
import shutil
import subprocess
from html.parser import HTMLParser
from pathlib import Path
import pytest

ROOT = Path(__file__).resolve().parents[1]


def test_website_contains_no_training_statistics_or_statistic_views():
    html = (ROOT / "web/index.html").read_text()
    js = (ROOT / "web/app.js").read_text()
    for forbidden in ("exact_match_accuracy", "test-accuracy", "metric-rows", "view-model", "training-facts", "Training epochs", "Character error rate"):
        assert forbidden not in html + js
    assert not re.search(r"\b(accuracy|epochs?|loss)\b", html + js, re.IGNORECASE)


def test_static_javascript_element_references_exist():
    class Elements(HTMLParser):
        def __init__(self):
            super().__init__()
            self.ids = []

        def handle_starttag(self, tag, attrs):
            self.ids.extend(value for key, value in attrs if key == "id")

    parser = Elements()
    parser.feed((ROOT / "web/index.html").read_text())
    assert len(parser.ids) == len(set(parser.ids))
    referenced = set(re.findall(r'\$\("([a-z-]+)"\)', (ROOT / "web/app.js").read_text()))
    assert referenced <= set(parser.ids)


def test_frontend_uncertainty_and_information_rendering():
    node = shutil.which("node")
    if not node:
        pytest.skip("Node is optional for the frontend smoke check")
    subprocess.run([node, "tests/frontend_smoke.mjs"], cwd=ROOT, check=True, capture_output=True, text=True)
