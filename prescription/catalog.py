"""Versioned Indian leaflets and opt-in, reviewed local imports."""
import hashlib
import json
import math
import re
import sqlite3
from datetime import date
from urllib.parse import urlsplit

SCHEMA = """
CREATE TABLE IF NOT EXISTS source(id TEXT PRIMARY KEY, metadata TEXT, enabled INTEGER DEFAULT 1);
CREATE TABLE IF NOT EXISTS product(id TEXT PRIMARY KEY, source_id TEXT REFERENCES source, brand TEXT, identity TEXT, enabled INTEGER DEFAULT 1);
CREATE TABLE IF NOT EXISTS ingredient(id TEXT PRIMARY KEY);
CREATE TABLE IF NOT EXISTS composition(product_id TEXT REFERENCES product, ingredient_id TEXT REFERENCES ingredient, strength TEXT, PRIMARY KEY(product_id,ingredient_id));
CREATE TABLE IF NOT EXISTS clinical(product_id TEXT REFERENCES product, field TEXT, content TEXT, source_id TEXT REFERENCES source, PRIMARY KEY(product_id,field,source_id));
CREATE TABLE IF NOT EXISTS price(product_id TEXT REFERENCES product, source_id TEXT REFERENCES source, observation TEXT, UNIQUE(product_id,source_id,observation));
CREATE TABLE IF NOT EXISTS quarantine(digest TEXT PRIMARY KEY, reason TEXT);
"""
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
                require(url.scheme == "https" and url.hostname and not url.username and s["country"]=="IN")
                require(s["review"]=="reviewed extract" and date.fromisoformat(s["retrieved"]) <= date.today())
                insert(db,"source","id=?", [s["id"], dumps(s)])
            for item in data["products"]:
                require(all(item[k] for k in ("id","brand","form","composition","source")))
                require(isinstance(item.get("aliases",[]),list))
                require(all(isinstance(v,str) and v.strip() for v in [item["brand"],item["form"],item["id"],*item.get("aliases",[])]))
                require(all(isinstance(item.get(k,""),str) for k in ("release","strength","route","family","manufacturer")))
                require(isinstance(item["composition"],dict))
                insert(db,"product","id=?", [item["id"],item["source"],item["brand"],dumps(item)])
                for name,strength in item["composition"].items():
                    require(name and isinstance(strength,str) and strength.strip())
                    db.execute("INSERT OR IGNORE INTO ingredient VALUES (?)",(name,))
                    insert(db,"composition","product_id=? AND ingredient_id=?", [item["id"],name,strength])
            for record in data["clinical"]:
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
                out[pid] = dict(identity=json.loads(identity),clinical={},prices=[],sources={"identity":sources[s]})
        for pid,key,v,s in db.execute("SELECT * FROM clinical"):
            if pid in out and s in sources:
                out[pid]["clinical"][key] = v
                out[pid]["sources"][key] = sources[s]
        for pid,s,raw in db.execute("SELECT * FROM price"):
            obs = json.loads(raw)
            if pid in out and s in sources and current(obs):
                out[pid]["prices"].append(dict(obs, source=sources[s]))
    return out


PATTERNS = {
    "strength": r"(?<![\d.])\d+(?:\.\d+)?\s*(?:mg|mcg|g|%)(?:\s*/\s*\d*\s*ml)?(?!\w)",
    "dose": r"\b\d+(?:\.\d+)?\s*(?:tablets?|tabs?|capsules?|caps?|ml|drops?)\b",
    "frequency":r"\b(?:OD|BD|BID|TDS|TID|QID|SOS|PRN|daily|twice daily|\d-\d-\d)\b",
    "duration":r"\b\d+\s*(?:days?|weeks?|months?)\b",
    "route":r"\b(?:oral|orally|PO|IV|IM|topical)\b",
    "form":r"\b(?:tablet|tab|capsule|cap|syrup|suspension|liquid|injection)\b",
    "release":r"\b(?:SR|ER|CR|XR|MR|fast release)\b",
}


def resolve(store, matcher, raw):
    """Only literal line evidence. No product is automatically confirmed."""
    text = " ".join(raw.split())
    hits = {k:list(re.finditer(v,text,re.I)) for k,v in PATTERNS.items()}
    fields = {k:[m.group() for m in matches] for k,matches in hits.items() if matches}
    result = dict(raw_text=raw, fields=fields, field_review=list(fields), status="unreadable",
                  candidate=None, product=None, information=None, review_required=True)
    if not re.search("[A-Za-z]{2}",text) or re.search(r"[^\x20-\x7e]",text):
        return result
    end = min([m.start() for matches in hits.values() for m in matches]+[len(text)])
    prefix = text[:end].strip(" .,")
    tail = text[end:]
    if not prefix:
        return dict(result,status="needs review")
    matched = matcher.match(prefix)
    candidates = []
    family = None
    for pid,row in products(store).items():
        ident = row["identity"]
        if prefix.casefold()==ident.get("family","").casefold():
            family=ident["family"]
        if prefix.casefold() in [n.casefold() for n in [ident["brand"],*ident.get("aliases",[])]]:
            candidates.append(row)
    name = candidates[0]["identity"]["brand"] if candidates else matched["medicine_name"]
    if not name and family:
        return dict(result,status="needs review",candidate=family,reason="family only")
    if not name:
        return dict(result,status="catalog match unavailable")
    result.update(candidate=name,status="needs review",reason="check variant and strength" if candidates else matched["reason"])
    # Any unexplained content, combination or ambiguous numeric context blocks resolution.
    remaining = list(tail)
    for matches in hits.values():
        for m in matches:
            remaining[m.start()-end:m.end()-end] = " "*(m.end()-m.start())
    if re.sub(r"\bfor\b|[ ,.;]","","".join(remaining),flags=re.I) or any(len(v)>1 for v in fields.values()):
        return result
    if candidates:
        def compatible(identity):
            for key in ("strength","form","release","route"):
                observed = fields.get(key,[""])[0].lower().replace(" ","")
                value = identity.get(key,"").lower().replace(" ","")
                if observed and observed != value:
                    return False
            return bool(fields.get("strength") and fields.get("form") and
                        (not identity.get("release") or fields.get("release")))
        options = [r for r in candidates if compatible(r["identity"])]
        if len(options)==1 and not fields.get("dose",[""])[0].lower().endswith("ml"):
            result.update(product=options[0],status="candidate identified")
        return result
    if matched["reason"]=="exact_reference_match" and len(name)>3 and not fields:
        result.update(status="candidate identified", information=store.lookup_information(name))
    return result
