"""Versioned Indian leaflets and opt-in, reviewed local imports."""
import hashlib
import json
import math
import re
import sqlite3
from datetime import date
from urllib.parse import urlsplit

from prescription.matching import MedicineMatcher
from prescription.reference import normalize_name

SCHEMA = """
CREATE TABLE IF NOT EXISTS source(id TEXT PRIMARY KEY, metadata TEXT, enabled INTEGER DEFAULT 1);
CREATE TABLE IF NOT EXISTS product(id TEXT PRIMARY KEY, source_id TEXT REFERENCES source, brand TEXT, identity TEXT, enabled INTEGER DEFAULT 1);
CREATE TABLE IF NOT EXISTS ingredient(id TEXT PRIMARY KEY);
CREATE TABLE IF NOT EXISTS composition(product_id TEXT REFERENCES product, ingredient_id TEXT REFERENCES ingredient, strength TEXT, PRIMARY KEY(product_id,ingredient_id));
CREATE TABLE IF NOT EXISTS clinical(product_id TEXT REFERENCES product, field TEXT, content TEXT, source_id TEXT REFERENCES source, PRIMARY KEY(product_id,field,source_id));
CREATE TABLE IF NOT EXISTS price(product_id TEXT REFERENCES product, source_id TEXT REFERENCES source, observation TEXT, UNIQUE(product_id,source_id,observation));
CREATE TABLE IF NOT EXISTS quarantine(digest TEXT PRIMARY KEY, reason TEXT);
"""
MIN_LEGACY_NAME_LENGTH = 5  # Conservative review rule, pending calibration.
FIELDS = {"uses","common_effects","serious_effects","precautions","contraindications","interactions"}
CATEGORIES = {"MRP","retail","ceiling","scheme"}


def current(obs, today=None):
    today = today or date.today()
    start = date.fromisoformat(obs.get("effective") or obs["retrieved"])
    return (obs["availability"] == "available" and start <= today and
            0 <= (today-date.fromisoformat(obs["retrieved"])).days <= 90 and
            (not obs.get("expires") or today <= date.fromisoformat(obs["expires"])))


def require(ok):
    if not ok:
        raise ValueError("Incomplete or invalid reference data")


def insert(db, table, keys, values):
    marks = ",".join("?" for _ in values)
    row = db.execute(f"SELECT * FROM {table} WHERE {keys}", values[:keys.count("?")]).fetchone()
    if row:
        if tuple(row)[:len(values)] != tuple(values):
            raise ValueError("Conflicting reference revision")
    else:
        db.execute(f"INSERT INTO {table} VALUES ({marks}{',1' if table in ('source','product') else ''})", values)


def sync(store, raw):
    digest = hashlib.sha256(raw).hexdigest()
    dumps = lambda x: json.dumps(x, sort_keys=True, allow_nan=False)
    try:
        data = json.loads(raw)
        with store.connect() as db:
            db.executescript(SCHEMA)
            db.execute("PRAGMA foreign_keys=ON")
            require(isinstance(data,dict) and all(isinstance(data.get(k),list) for k in ("sources","products","clinical","prices")))
            for s in data["sources"]:
                require(all(s[k] for k in ("id","publisher","url","revision","retrieved","rights","country","type","review")))
                url = urlsplit(s["url"])
                require(url.scheme == "https" and url.hostname and not url.username and
                        (s["country"]=="IN" or (s["country"]=="GB" and
                         s["type"]=="ingredient guidance" and url.hostname=="www.nhs.uk")))
                require(s["review"]=="reviewed extract" and date.fromisoformat(s["retrieved"]) <= date.today())
                insert(db,"source","id=?", [s["id"], dumps(s)])
            for item in data["products"]:
                require(all(item[k] for k in ("id","brand","form","composition","source")))
                require(isinstance(item.get("aliases",[]),list))
                require(all(isinstance(v,str) and v.strip() for v in [item["brand"],item["form"],item["id"],*item.get("aliases",[])]))
                require(all(isinstance(item.get(k,""),str) for k in ("release","strength","route","family","manufacturer")))
                require(isinstance(item["composition"],dict))
                publisher=db.execute("SELECT metadata FROM source WHERE id=?",(item["source"],)).fetchone()
                require(publisher and json.loads(publisher[0])["country"]=="IN")
                # Older installations predate the TUSQ-Dx family label. Match
                # the entire previous identity and keep the local enabled flag.
                if item["id"] == "in-tusq-dx-liquid" and item.get("family") == "Tusq":
                    previous = dict(item)
                    del previous["family"]
                    db.execute(
                        "UPDATE product SET identity=? WHERE id=? AND source_id=? AND brand=? AND identity=?",
                        (dumps(item), item["id"], item["source"], item["brand"], dumps(previous)),
                    )
                insert(db,"product","id=?", [item["id"],item["source"],item["brand"],dumps(item)])
                for name,strength in item["composition"].items():
                    require(name and isinstance(strength,str) and strength.strip())
                    db.execute("INSERT OR IGNORE INTO ingredient VALUES (?)",(name,))
                    insert(db,"composition","product_id=? AND ingredient_id=?", [item["id"],name,strength])
            for record in data["clinical"]:
                src=db.execute("SELECT metadata FROM source WHERE id=?",(record["source"],)).fetchone()
                require(src)
                meta=json.loads(src[0])
                if meta["country"]!="IN":
                    identity=db.execute("SELECT identity FROM product WHERE id=?",(record["product"],)).fetchone()
                    allowed = {"https://www.nhs.uk/medicines/azithromycin/side-effects-of-azithromycin/": {"Azithromycin":"500 mg"},
                               "https://www.nhs.uk/medicines/azithromycin/about-azithromycin/": {"Azithromycin":"500 mg"},
                               "https://www.nhs.uk/medicines/omeprazole/": {"Omeprazole":"20 mg"},
                               "https://www.nhs.uk/medicines/paracetamol-for-adults/": {"Paracetamol":"650 mg"}}
                    require(identity and allowed.get(meta["url"]) == json.loads(identity[0])["composition"])
                for k,v in record["fields"].items():
                    require(k in FIELDS and isinstance(v,str) and v.strip())
                    row = db.execute("SELECT content FROM clinical WHERE product_id=? AND field=?",(record["product"],k)).fetchone()
                    require(not row or row[0]==v)
                    db.execute("INSERT OR IGNORE INTO clinical VALUES(?,?,?,?)",(record["product"],k,v,record["source"]))
            for obs in data["prices"]:
                require(obs["category"] in CATEGORIES and obs["currency"]=="INR" and obs["unit"])
                require(all(type(obs[k]) in (float,int) and math.isfinite(obs[k]) and obs[k]>0 for k in ("amount","quantity")))
                require(obs["availability"] in {"available","unavailable"})
                src=db.execute("SELECT metadata FROM source WHERE id=?",(obs["source"],)).fetchone()
                require(src and json.loads(src[0])["type"]=="price observation")
                require(date.fromisoformat(obs["retrieved"])<=date.today())
                for k in ("expires","effective"):
                    if obs.get(k):
                        date.fromisoformat(obs[k])
                current(obs)
                for previous, in db.execute("SELECT observation FROM price WHERE product_id=? AND source_id=?",(obs["product"],obs["source"])):
                    old=json.loads(previous)
                    if all(old.get(k)==obs.get(k) for k in ("quantity","unit","category","retrieved","effective")):
                        require(old==obs)
                db.execute("INSERT OR IGNORE INTO price VALUES(?,?,?)",(obs["product"],obs["source"],dumps(obs)))
    except (ValueError, KeyError, TypeError, AttributeError, sqlite3.IntegrityError) as exc:
        with store.connect() as db:
            db.executescript(SCHEMA)
            db.execute("INSERT OR REPLACE INTO quarantine VALUES(?,?)",(digest,type(exc).__name__))
        raise ValueError("Rejected reference update. Previous version retained.") from exc
    return digest


def products(store):
    with store.connect() as db:
        sources = {k:json.loads(m) for k,m in db.execute("SELECT id,metadata FROM source WHERE enabled")}
        out = {}
        for pid,s,identity in db.execute("SELECT id,source_id,identity FROM product WHERE enabled"):
            if s in sources:
                parsed=json.loads(identity)
                parsed["components"]=components(parsed["composition"])
                out[pid] = dict(identity=parsed,clinical={},prices=[],sources={"identity":sources[s]})
        for pid,key,v,s in db.execute("SELECT * FROM clinical"):
            if pid in out and s in sources:
                out[pid]["clinical"][key] = v
                out[pid]["sources"][key] = sources[s]
        latest={}
        for pid,s,raw in db.execute("SELECT * FROM price"):
            obs = json.loads(raw)
            if pid not in out or s not in sources or (obs.get("effective") or obs["retrieved"])>date.today().isoformat():
                continue
            key=(pid,s,obs["category"],obs["quantity"],obs["unit"])
            rank=(obs["retrieved"],obs.get("effective") or "",obs["availability"]!="available")
            if key not in latest or rank>latest[key][0]:
                latest[key]=(rank,obs)
        for (pid,s,*_),(_,obs) in latest.items():
            if current(obs):
                out[pid]["prices"].append(dict(obs, source=sources[s]))
    return out


SLOT = r"(?:[0-9]+/[1-9][0-9]*|[01]|[½¼¾])"
SCHEDULE = rf"(?<![\w./–—-])(?:{SLOT}\s*[-–—]\s*{SLOT}\s*[-–—]\s*{SLOT}|[01] +[01] +[01])(?![\w./–—-])"
WEEKDAY = r"(?:mon(?:day)?|tue(?:sday)?|wed(?:nesday)?|thu(?:rsday)?|fri(?:day)?|sat(?:urday)?|sun(?:day)?)"
PATTERNS = {
    "strength": r"(?<![\d.])\d+(?:\.\d+)?\s*(?:mg|mcg|g|%)(?:\s*/\s*(?:\d+(?:\.\d+)?)?\s*ml)?(?!\w)",
    "quantity": r"\b(?:qty\.?\s*[:=]?\s*\d+(?:\s+(?:tablets|capsules))?|[1-9]\d\s+(?:tablets|capsules))\b",
    "dose": r"\b\d+(?:\.\d+)?\s*(?:tablets?|tabs?|capsules?|caps?|ml|drops?|tsp|teaspoons?)\b",
    "frequency":rf"{SCHEDULE}|\b(?:OD|BD|BID|TDS|TID|QID|SOS|PRN|as needed|once daily|twice daily|daily|(?:once|twice) weekly|weekly (?:once|twice)|weekly|every other day|alternate[- ]days?)\b",
    "weekdays":rf"\b{WEEKDAY}\s*(?:and|&|,)\s*{WEEKDAY}\b",
    "duration":r"\b\d+\s*(?:days?|weeks?|months?)\b",
    "time_of_day":r"\b(?:morning|afternoon|evening|night|bedtime)\b",
    "meal_instruction":r"\b(?:(?:before|after|with) (?:food|meals?|breakfast|lunch|dinner)|(?:on (?:an )?)?empty stomach)\b",
    "route":r"\b(?:oral|orally|PO|IV|IM|topical)\b",
    "form":r"\b(?:tablet|tab|capsule|cap|syp|syrup|suspension|liquid|injection|cream|ointment|gel|drops)\b",
    "release":r"\b(?:SR|ER|CR|XR|MR|fast release)\b",
}


ALIASES={
    "t":"tablet","tab":"tablet","cap":"capsule","syp":"syrup","syr":"syrup",
    "susp":"suspension","inj":"injection","oint":"ointment","po":"oral","orally":"oral",
}
LEADING_FORM = re.compile(
    r"^(t(?=[.\s])|tab(?:let)?|cap(?:sule)?|syp|syr(?:up)?|susp(?:ension)?|"
    r"inj(?:ection)?|oint(?:ment)?|liquid|cream|gel|drops)"
    r"\b(?:[.:-]\s*|\s+[-:]?\s*)(?=[A-Za-z])", re.I,
)
NUMBER=r"\d+(?:\.\d+)?"


def components(composition):
    result=[]
    for ingredient,value in composition.items():
        m=re.fullmatch(rf"({NUMBER})\s*(mcg|mg|g|%)(?:\s*/\s*({NUMBER})?\s*(ml))?",value,re.I)
        result.append(dict(ingredient=ingredient,original=value,quantity=m[1] if m else None,
                           unit=m[2] if m else None,denominator=m[3] if m else None,
                           denominator_unit=m[4] if m else None))
    return result


def snapshot(store):
    rows=products(store)
    with store.connect() as db:
        sources=db.execute("SELECT id,enabled FROM source ORDER BY id").fetchall()
    content=json.dumps([rows,store.reference_entries(),sources],sort_keys=True)
    return hashlib.sha256(content.encode()).hexdigest()


def canonical(value):
    value=value.casefold().strip(". ").replace(" ","")
    return ALIASES.get(value,value)


def parse(raw):
    name, fields, _ = parse_spans(raw)
    return name, fields


def parse_spans(raw):
    """Return compatible legacy fields and typed evidence indexed into raw text."""
    chars=[]
    offsets=[]
    for word in re.finditer(r"\S+",raw):
        if chars:
            chars.append(" ")
            offsets.append(word.start()-1)
        chars.extend(word[0])
        offsets.extend(range(word.start(),word.end()))
    text="".join(chars)
    prefix=re.match(r"^(?:(?:\(\d+\)|\d+[.)])\s*(?=[A-Za-z])|[-–•]\s+)",text)
    if prefix:
        text=text[prefix.end():]
        offsets=offsets[prefix.end():]
    leading_form=LEADING_FORM.match(text)
    # A bare three-digit suffix before "tablet" is ambiguous. Retain the
    # number as evidence, never as a tablet count or an assumed mg value.
    remaining=list(text)
    fields={}
    spans=[]
    if leading_form:
        form=leading_form[1]
        left,right=offsets[0],offsets[len(form)-1]+1
        fields["form"]=["Tab" if form.casefold()=="t" else form]
        remaining[:leading_form.end()]=" "*leading_form.end()
        spans.append(dict(field="form",raw=raw[left:right],start=left,end=right,
                          value=canonical(form),status="observed"))
    for key,pattern in PATTERNS.items():
        for match in re.finditer(pattern,text,re.I):
            start,end=match.span()
            if key in {"strength","dose","duration"}:
                # Keep a malformed number in the unresolved text. Never read
                # the last digit of a split decimal or the denominator as dose.
                if (any(not n.strip("0.") for n in re.findall(NUMBER,match.group()))
                        or re.search(r"(?:(?<![\w–—-])\d+[.,]?\s+|[/]\s*|\d[,.]\s*|(?<!\w)-)$","".join(remaining[:start]))
                        ):
                    continue
            if key=="dose" and re.fullmatch(r"\d{3,}\s*(?:tablets?|tabs?|capsules?|caps?)",match.group(),re.I):
                continue
            # Only consume a duration separator after an explicit schedule.
            # An X attached to a brand may denote a different formulation.
            if key=="duration":
                separator=re.search(r"(?<!\S)[x×]\s*$",text[:start],re.I)
                if separator and any(text[:separator.start()].rstrip().endswith(freq)
                                     for freq in fields.get("frequency",[])):
                    remaining[separator.start():start]=" "*(start-separator.start())
            # Strength owns its denominator. No two fields can claim the same span.
            if "".join(remaining[start:end])!=match.group():
                continue
            fields.setdefault(key,[]).append(match.group())
            left,right=offsets[start],offsets[end-1]+1
            value,status=field_value(key,match.group())
            spans.append(dict(field=key,raw=raw[left:right],start=left,end=right,
                              value=value,status=status))
            remaining[start:end]=" "*(end-start)
    name=re.sub(r"\bfor\b(?=\s*$)","","".join(remaining),flags=re.I)
    return name.strip(" .,;"),fields,sorted(spans,key=lambda span:span["start"])


def field_value(key, text):
    if key == "frequency":
        if re.fullmatch(SCHEDULE,text,re.I):
            return dict(zip(("morning","afternoon","night"),re.split(r"\s*[-–—]\s*| +",text))),"observed"
        if text.upper() in {"OD","BD","BID","TDS","TID","QID","PRN","SOS"}:
            return None,"ambiguous abbreviation"
    if key == "duration":
        match=re.fullmatch(r"(\d+)\s*(days?|weeks?|months?)",text,re.I)
        return {"amount":int(match[1]),"unit":match[2].lower()},"observed"
    if key == "strength":
        return components({"observed":text})[0],"observed"
    if key == "weekdays":
        return [day[:3].lower() for day in re.findall(WEEKDAY,text,re.I)],"observed"
    return canonical(text) if key=="form" else text.casefold(),"observed"


def product_names(identity):
    """Only single ingredient products are searchable by one generic name."""
    yield identity["brand"]
    yield from identity.get("aliases", [])
    if len(identity["composition"]) == 1:
        yield from identity["composition"]


def compatible(identity, fields):
    if any(len(v) > 1 for v in fields.values()):
        return False
    if "unconfirmed_number" in fields:
        number = re.escape(fields["unconfirmed_number"][0])
        if not re.fullmatch(number + r"\s*(mg|mcg|g)", identity.get("strength", ""), re.I):
            return False
    if identity["form"] == "tablet" and any(v.lower().endswith("ml") for v in fields.get("dose", [])):
        return False
    return all(key not in fields or canonical(fields[key][0]) == canonical(identity.get(key, ""))
               for key in ("strength", "form", "release", "route"))


def compatible_products(rows, fields):
    """Filter enabled product records by the written form and other evidence."""
    return [row for row in rows if compatible(row["identity"], fields)]


def browse_prefix(store, prefix, form="", evidence=""):
    """Browse local references using letters entered by the reviewer."""
    if not isinstance(prefix, str) or not re.fullmatch(r"[A-Za-z][A-Za-z -]{0,29}", prefix.strip()):
        raise ValueError("Enter the first letters you can read.")
    if not isinstance(form, str) or len(form) > 40:
        raise ValueError("Invalid written form.")
    if not isinstance(evidence, str) or len(evidence)>512:
        raise ValueError("Invalid transcription.")
    name, fields = parse(evidence)
    # A number without a unit constrains variants but does not establish a dose.
    number = re.fullmatch(r"([a-zA-Z?… .-]+?) +([0-9]{2,})",name)
    if number and "strength" not in fields:
        fields["unconfirmed_number"]=[number[2]]
        name=number[1]
    if re.search(r"[0-9+/]|\bor\b",name,re.I):
        return {"matches": [], "total": 0}
    prefix = normalize_name(prefix)
    active = products(store)
    names = {normalize_name(row["identity"]["brand"]) for row in active.values()}
    matches = []
    for row in active.values():
        identity = row["identity"]
        if not compatible(identity, fields) or (form and canonical(identity["form"]) != canonical(form)):
            continue
        if any(normalize_name(name).startswith(prefix) for name in product_names(identity)):
            matches.append(dict(name=identity["brand"], example=row))
    if not form and not fields:
        for reference in store.reference_entries():
            name = reference["name"]
            key = normalize_name(name)
            if key in names or not key.startswith(prefix):
                continue
            info = store.lookup_information(name)
            if info:
                matches.append(dict(name=name, info=info))
    matches.sort(key=lambda record: (record["name"].casefold(),
                                    record.get("example", {}).get("identity", {}).get("id", "")))
    return {"matches": matches[:8], "total": len(matches)}


def comparison(store, matcher, active, name, fields, raw):
    """Rank spellings together, then check evidence before offering an edit."""
    if len(name)<MIN_LEGACY_NAME_LENGTH or not re.fullmatch(r"[A-Za-z]+(?:[ -][A-Za-z]+)*",name):
        return {}
    names=set(matcher.names.values())
    for product in active:
        names.update(product_names(product["identity"]))
    combined=MedicineMatcher(({"medicine_name":n} for n in sorted(names)),
                             threshold=matcher.threshold,margin=matcher.margin)
    match=combined.match(name)
    target=match["medicine_name"]
    if match["reason"]!="fuzzy_reference_match" or len(target)<MIN_LEGACY_NAME_LENGTH:
        return {}
    linked=[p for p in active
            if any(normalize_name(n)==normalize_name(target) for n in product_names(p["identity"]))]
    compatible_rows=compatible_products(linked,fields)
    if linked:
        if not compatible_rows:
            return {}
    elif fields:
        return {}
    else:
        # An inactive structured brand cannot reappear via the older CSV.
        with store.connect() as db:
            if db.execute("SELECT 1 FROM product WHERE brand=? COLLATE NOCASE",(target,)).fetchone():
                return {}
    # Keep all original numbers, units and instructions in the proposed edit.
    pattern=r"(?<![A-Za-z])"+re.escape(name)+r"(?![A-Za-z])"
    edited,count=re.subn(pattern,lambda _:target,raw,flags=re.I)
    if count!=1:
        return {}
    from rapidfuzz.distance import Levenshtein
    edits=Levenshtein.editops(name.casefold(),target.casefold())
    if len(edits)>2:
        return {}
    changes=[dict(operation=op.tag,position=op.src_pos+1,
                  before=name[op.src_pos:op.src_pos+1] if op.tag!="insert" else "",
                  after=target[op.dest_pos:op.dest_pos+1] if op.tag!="delete" else "") for op in edits]
    preview=store.lookup_information(target) if not fields and not linked else None
    example=None
    if len(compatible_rows)==1 and {"strength","form"}<=fields.keys():
        row=compatible_rows[0]
        identity=row["identity"]
        brand_names=[identity["brand"],*identity.get("aliases",[])]
        if (any(normalize_name(name)==normalize_name(target) for name in brand_names)
                and (not identity.get("release") or fields.get("release"))):
            example=row
    return dict(suggestion=target,proposed_text=edited,status="needs review",reason="similar spelling only",
                spelling_edits=changes,suggestion_info=preview,suggestion_product=example)


def related_reference(store, matcher, active, raw, fields):
    """Find a nearby catalog spelling for review, keeping all OCR numbers literal."""
    from rapidfuzz.distance import DamerauLevenshtein
    if set(fields) - {"unconfirmed_number", "form", "dose", "frequency", "duration", "time_of_day", "meal_instruction"}:
        return {}
    text=re.sub(r"^(?:t|tab|cap)\.\s*", "", raw.strip(), flags=re.I)
    match=re.fullmatch(r"([a-z]{4,24})(?:\s*[- ]?\d{1,4}(?:k|cap)?)?\.?",text,re.I)
    if not match:
        return {}
    spelling=match[1].lower()
    # Prefer names that share the first three letters and allow a small
    # number of edits. Keep ambiguous lookalikes out of the results.
    catalog={name.lower():name for name in matcher.names.values()
             if name.isascii() and name.isalpha()}
    brands={}
    for product in active:
        brand=product["identity"]["brand"]
        if brand.isascii() and brand.isalpha():
            catalog[brand.lower()]=brand
            brands.setdefault(brand.lower(),[]).append(product)
    ranked=sorted((DamerauLevenshtein.distance(spelling,key),key)
                  for key in catalog if key.startswith(spelling[:3]) and len(key)>=4)
    if not ranked:
        return {}
    distance,key=ranked[0]
    if not 0<distance<=(3 if len(key)>=8 and len(spelling)>=7 else 2):
        return {}
    if len(ranked)>1 and ranked[1][0]-distance<2:
        return {}
    target=catalog[key]
    reference=store.lookup_information(target)
    variants=brands.get(key,[])
    with store.connect() as db:
        known_brand=db.execute("SELECT 1 FROM product WHERE brand=? COLLATE NOCASE",(target,)).fetchone()
    if known_brand and not variants:
        return {}
    if fields.get("form") and variants:
        forms={canonical(value) for value in fields["form"]}
        variants=[p for p in variants if canonical(p["identity"]["form"]) in forms]
        if not variants:
            return {}
    if not variants and (not reference or not reference.get("uses")):
        return {}
    # A variant is an example from the catalog. Its strength does not
    # change the OCR or constrain clinical decisions about the prescription.
    example=variants[0] if len(variants)==1 else None
    if example:
        identity=example["identity"]
        variant_name=identity["brand"]+" "+identity.get("strength","").removesuffix(" mg")
        reference=store.lookup_information(variant_name.strip()) or reference
    return {"name":target,"example":example,"information":reference}


def resolve(store, matcher, raw):
    name,fields,spans=parse_spans(raw)
    result=dict(raw_text=raw,fields=fields,field_spans=spans,field_review=list(fields),status="unreadable",
                candidate=None,product=None,options=[],information=None,review_required=True)
    if any(c.isalpha() and not c.isascii() for c in raw):
        return dict(result,status="unsupported")
    if re.search(r"\b[A-Za-z]+\s*(?:/|\bor\b)\s*[A-Za-z]+\b",name,re.I):
        return dict(result,status="needs review",reason="possible alternatives on one line")
    if not name and "frequency" in fields:
        return dict(result,status="schedule · check timing",reason="schedule only",kind="schedule")
    if not re.search("[A-Za-z]{2}",name):
        return result
    choices=[]
    family=None
    suffix=re.fullmatch(r"(.+?)[ -](\d{2,})",name)
    if suffix and "strength" not in fields:
        name,number=suffix.groups()
        fields["unconfirmed_number"]=[number]
        result["field_review"]=list(fields)
    active=list(products(store).values())
    generic=[]
    for row in active:
        identity=row["identity"]
        if name.casefold()==identity.get("family","").casefold():
            family=identity["family"]
        if name.casefold() in [n.casefold() for n in [identity["brand"],*identity.get("aliases",[])]]:
            choices.append(row)
        elif len(identity["composition"])==1 and name.casefold()==next(iter(identity["composition"])).casefold():
            generic.append(row)
    if not choices and family:
        return dict(result,status="needs review",candidate=family,reason="family only")
    if choices or generic:
        ingredient_only=not choices
        rows=choices or generic
        options=compatible_products(rows,fields)
        candidate=next(iter(rows[0]["identity"]["composition"])) if ingredient_only else rows[0]["identity"]["brand"]
        result.update(candidate=candidate,status="needs review",
                      reason="ingredient only" if ingredient_only else "verify strength, formulation and route")
        result["options"]=[{k:r["identity"].get(k,"") for k in
                            ("id","brand","strength","form","release","manufacturer")} for r in options]
        if ingredient_only and not fields:
            result["information"]=store.lookup_information(candidate)
        if not options:
            result.update(candidate=None,reason="no compatible formulation")
        elif not ingredient_only and len(options)==1 and "strength" in fields and "form" in fields:
            ident=options[0]["identity"]
            if not ident.get("release") or fields.get("release"):
                result.update(product=options[0],status="candidate identified",reason="compatible observed fields")
        return result
    match=matcher.match(name)
    if "unconfirmed_number" in fields or match["reason"]!="exact_reference_match":
        result["status"]="catalog match unavailable"
        result.update(comparison(store,matcher,active,name,fields,raw))
        if not result.get("suggestion"):
            related=related_reference(store,matcher,active,raw,fields)
            if related:
                result.update(status="needs review",reason="similar catalog name",related_reference=related)
                if re.search(r"\d+cap\.?$",raw.strip(),re.I):
                    # A fused unit after an uncertain name can be an OCR error.
                    fields.pop("dose",None)
                    result["field_review"]=list(fields)
        return result
    candidate=match["medicine_name"]
    # A short standalone reading can itself be a different valid brand.
    if len(candidate) < MIN_LEGACY_NAME_LENGTH:
        return dict(result,status="needs review",reason="short name ambiguous")
    info=store.lookup_information(candidate)
    if not info:
        return dict(result,status="catalog match unavailable",reason="no active product reference")
    result.update(status="needs review",candidate=candidate,reason="name only")
    if not fields:
        result.update(information=info)
    return result



def review_candidates(store,matcher,primary,hypotheses,observed):
    """Return up to three distinct names. Beam results never select a product."""
    if primary.get("reason") in {"checkpoint disagreement", "crop disagreement", "reading reached token limit"}:
        return []
    output=[]
    keys=set()
    guarded=("strength","form","route","release")
    for i,hypothesis in enumerate(hypotheses or [{"text":primary["raw_text"]}]):
        if hypothesis.get("truncated"):
            continue
        row=primary if i==0 else resolve(store,matcher,hypothesis["text"])
        if i and any([canonical(v) for v in observed[k]]!=
                     [canonical(v) for v in row["fields"].get(k,[])] for k in guarded if observed.get(k)):
            continue
        # An alternate beam cannot override explicitly read numbers or a
        # multi-ingredient/alternative expression.
        if i and (re.findall(NUMBER,primary["raw_text"])!=re.findall(NUMBER,hypothesis["text"]) or
                  re.search(r"\+|/|\bor\b",parse(primary["raw_text"])[0],re.I)):
            continue
        related=row.get("related_reference") or {}
        name=row.get("candidate") or row.get("suggestion") or related.get("name")
        if not name or normalize_name(name) in keys:
            continue
        keys.add(normalize_name(name))
        output.append(dict(name=name,evidence=hypothesis["text"],method=hypothesis.get("method","greedy"),
                           confidence=None,status="review required",
                           info=row.get("information") or row.get("suggestion_info") or related.get("information"),
                           example=row.get("product") or row.get("suggestion_product") or related.get("example")))
        if len(output)==3:
            break
    if not output and primary["status"] in {"catalog match unavailable","unreadable"}:
        return partial_names(store, primary["raw_text"])
    return output


def partial_names(store, raw):
    """Explicit gaps only. Never promote a search hit into a resolved identity."""
    name, fields = parse(raw)
    match = re.fullmatch(r"([A-Za-z?]{3,32})(?:…|\.{2,})?", name)
    if not match or not re.search(r"…|\?|\.{2,}", raw):
        return []
    fragment = match[1].lower()
    visible = fragment.replace("?", "")
    if len(visible) < 3 or not fragment[0].isalpha():
        return []
    pattern = fragment.replace("?", "[a-z]")
    hits = {}
    for product in products(store).values():
        identity = product["identity"]
        if not compatible(identity, fields):
            continue
        for label in product_names(identity):
            if len(label) <= len(visible) or not re.match(pattern, label.casefold()):
                continue
            hits[label] = dict(name=label, evidence=raw, method="partial", confidence=None,
                               status="review required", explanation=(
                                   f"This may read {label} because {visible.upper()} appears in order. "
                                   "Check the missing letters and formulation against the original."))
    return sorted(hits.values(), key=lambda hit: (len(hit["name"]), hit["name"]))[:3]
