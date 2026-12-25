"""Fetch supplementary US labeling using catalog ingredients and dosage forms."""
import json
import re
from functools import lru_cache
from urllib.error import HTTPError, URLError
from urllib.parse import urlencode
from urllib.request import urlopen
from uuid import UUID

from prescription.reference import normalize_name

# Only forms with an unambiguous route are supported here.
FORMS = {
    "tablet": ("ORAL", {"TABLET", "TABLET, FILM COATED", "TABLET, COATED"}),
    "capsule": ("ORAL", {"CAPSULE", "CAPSULE, LIQUID FILLED"}),
    "syrup": ("ORAL", {"SYRUP"}),
    "suspension": ("ORAL", {"SUSPENSION"}),
    "cream": ("TOPICAL", {"CREAM"}),
    "ointment": ("TOPICAL", {"OINTMENT"}),
    "gel": ("TOPICAL", {"GEL"}),
}
US_NAMES = {"paracetamol": "acetaminophen", "fexofenadine": "fexofenadine hydrochloride"}
LABEL_FIELDS = {
    "uses": ("indications_and_usage", "purpose"),
    "side_effects": ("adverse_reactions",),
    "warnings": ("boxed_warning", "warnings", "warnings_and_cautions", "contraindications"),
}


def product_key(name):
    return re.sub(r"(?<=\d) +(?=(?:mg|mcg|g|ml)\b)", "", normalize_name(name))


def query(dataset, search, limit):
    params = urlencode({"search": search, "limit": limit})
    try:
        with urlopen(f"https://api.fda.gov/drug/{dataset}.json?{params}", timeout=5) as response:
            return json.load(response).get("results", [])
    except HTTPError as error:
        if error.code == 404:
            return []
        raise


def excerpts(label, fields):
    sections = []
    for field in fields:
        values = label.get(field)
        if isinstance(values, list) and values and isinstance(values[0], str):
            content = " ".join(values[0].split())
            if len(content) > 520:
                content = content[:520].rsplit(" ", 1)[0] + "…"
            if content:
                sections.append(content)
    return sections


@lru_cache(maxsize=128)
def fetch(ingredient, form):
    """Only look up a current single-ingredient NDC with a compatible form."""
    name = ingredient.casefold()
    name = US_NAMES.get(name, name)
    if form not in FORMS or not re.fullmatch(r"[a-z0-9][a-z0-9 ().-]{0,99}", name):
        return None
    route, forms = FORMS[form]
    form_terms = " OR ".join(f'dosage_form.exact:"{value}"' for value in sorted(forms))
    records = query("ndc", f'generic_name:"{name}" AND route:"{route}" AND ({form_terms})', 12)
    ndcs = set()
    for record in records:
        ingredients = record.get("active_ingredients", [])
        ndc = record.get("product_ndc", "")
        if (record.get("generic_name", "").casefold() == name
                and len(ingredients) == 1 and ingredients[0].get("name", "").casefold() == name
                and record.get("route") == [route] and record.get("dosage_form") in forms
                and record.get("marketing_category") in {"NDA", "ANDA", "OTC MONOGRAPH DRUG"}
                and re.fullmatch(r"\d{4,6}-\d{2,4}", ndc)):
            ndcs.add(ndc)
    if not ndcs:
        return None
    ndc_terms = " OR ".join(f'openfda.product_ndc:"{ndc}"' for ndc in sorted(ndcs))
    for label in query("label", f'({ndc_terms}) AND openfda.generic_name:"{name}" AND openfda.route:"{route}"', 8):
        metadata = label.get("openfda", {})
        if ([value.casefold() for value in metadata.get("substance_name", [])] != [name]
                or metadata.get("route") != [route]
                or not ndcs.intersection(metadata.get("product_ndc", []))):
            continue
        try:
            label_id = UUID(label.get("set_id", ""))
        except (ValueError, TypeError, AttributeError):
            continue
        details = {key: excerpts(label, fields) for key, fields in LABEL_FIELDS.items()}
        if any(details.values()):
            return {
                "ingredient": name, "form": form, "details": details,
                "source_url": f"https://dailymed.nlm.nih.gov/dailymed/drugInfo.cfm?setid={label_id}",
            }
    return None


def lookup(ingredient, form):
    try:
        label = fetch(ingredient, form)
    except (URLError, OSError, ValueError, AttributeError, TypeError):
        return {"status": "unavailable"}
    return {"status": "found", "label": label} if label else {"status": "no_label"}
