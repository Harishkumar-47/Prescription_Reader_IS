"""Local accounts. Store only opt-in text records and hashed session tokens."""
import hashlib
import hmac
import json
import re
import secrets
import sqlite3
import time
from datetime import date



DDL = """
CREATE TABLE IF NOT EXISTS patient(id INTEGER PRIMARY KEY, username TEXT UNIQUE, salt BLOB, verifier BLOB, role TEXT);
CREATE TABLE IF NOT EXISTS session(digest BLOB PRIMARY KEY, patient_id INTEGER REFERENCES patient, expires INTEGER);
CREATE TABLE IF NOT EXISTS patient_profile(
 patient_id INTEGER PRIMARY KEY REFERENCES patient ON DELETE CASCADE,
 full_name TEXT, phone TEXT, email TEXT, doctor_details TEXT, treatment TEXT, recovery BLOB);
CREATE TABLE IF NOT EXISTS doctor(id INTEGER PRIMARY KEY, name TEXT, clinic TEXT, active INTEGER DEFAULT 1);
CREATE TABLE IF NOT EXISTS prescription(id INTEGER PRIMARY KEY AUTOINCREMENT, patient_id INTEGER NOT NULL REFERENCES patient, doctor_id INTEGER REFERENCES doctor, created TEXT DEFAULT CURRENT_TIMESTAMP);
CREATE TABLE IF NOT EXISTS prescription_item(id INTEGER PRIMARY KEY, prescription_id INTEGER REFERENCES prescription ON DELETE CASCADE, product_id TEXT REFERENCES product, original TEXT, dose TEXT, frequency TEXT, duration TEXT, route TEXT, evidence TEXT, review_state TEXT);
CREATE TABLE IF NOT EXISTS correction(id INTEGER PRIMARY KEY, item_id INTEGER REFERENCES prescription_item ON DELETE CASCADE, actor INTEGER REFERENCES patient, label TEXT, created TEXT DEFAULT CURRENT_TIMESTAMP);
"""


def migrate(db):
    db.executescript(DDL)
    for table,column in (("doctor","specialization"),("prescription","issued_on")):
        if column not in {row[1] for row in db.execute(f"PRAGMA table_info({table})")}:
            db.execute(f"ALTER TABLE {table} ADD COLUMN {column} TEXT")


def token_hash(token):
    return hashlib.sha256(token.encode()).digest()


def text(value, limit=100):
    if not isinstance(value,str) or not 0 < len(value.strip()) <= limit:
        raise ValueError("Check the required text fields.")
    return value.strip()


def authenticate(db, action, payload):
    username = text(payload.get("username"),48).lower()
    password = payload.get("password")
    if not re.fullmatch("[a-z0-9_.-]{3,48}",username) or not isinstance(password,str) or not 12<=len(password)<=256:
        raise ValueError("Use a 3–48 character username and a 12–256 character password.")
    row = db.execute("SELECT id,salt,verifier FROM patient WHERE username=?",(username,)).fetchone()
    salt = row["salt"] if row else secrets.token_bytes(16)
    hashed = hashlib.scrypt(password.encode(),salt=salt,n=32768,r=8,p=1,maxmem=67108864)
    if action=="register":
        if row:
            raise ValueError("Username unavailable.")
        uid = db.execute("INSERT INTO patient(username,salt,verifier,role) VALUES(?,?,?,'patient')",
                         (username,salt,hashed)).lastrowid
    elif row and hmac.compare_digest(row["verifier"],hashed):
        uid=row["id"]
    else:
        raise ValueError("Invalid credentials.")
    token=secrets.token_urlsafe(32)
    db.execute("INSERT INTO session VALUES(?,?,?)",(token_hash(token),uid,int(time.time())+28800))
    return token


PROFILE_FIELDS = {"full_name":100, "phone":24, "email":254, "doctor_details":250, "treatment":150}


def profile(db, uid, values=None):
    if values is not None:
        fields = [text(values[k], limit) if values.get(k) else "" for k, limit in PROFILE_FIELDS.items()]
        if fields[1] and not re.fullmatch(r"(?=(?:[^0-9]*[0-9]){7,15}[^0-9]*$)[+0-9 ()-]+",fields[1]):
            raise ValueError("Check the phone number.")
        if fields[2] and not re.fullmatch(r"[^@\s]+@[^@\s]+[.][^@\s]+",fields[2]):
            raise ValueError("Check the email address.")
        db.execute("INSERT OR IGNORE INTO patient_profile(patient_id) VALUES(?)",(uid,))
        db.execute("UPDATE patient_profile SET full_name=?,phone=?,email=?,doctor_details=?,treatment=? WHERE patient_id=?",(*fields,uid))
    row=db.execute("SELECT * FROM patient_profile WHERE patient_id=?",(uid,)).fetchone()
    return {k:row[k] or "" if row else "" for k in PROFILE_FIELDS}


def issue_code(db,uid):
    code=secrets.token_urlsafe(24)
    db.execute("INSERT INTO patient_profile(patient_id,recovery) VALUES(?,?) "
               "ON CONFLICT(patient_id) DO UPDATE SET recovery=excluded.recovery",(uid,token_hash(code)))
    return code


def account(store, token, action, payload):
    with store.connect() as db:
        db.row_factory=sqlite3.Row
        db.execute("PRAGMA foreign_keys=ON")
        db.execute("DELETE FROM session WHERE expires<=?",(int(time.time()),))
        key=token_hash(token)
        if action=="reset":
            username=text(payload.get("username"),48).lower()
            password=text(payload.get("password"),256)
            if len(password)<12 or password!=payload["password"]:
                raise ValueError("Use at least 12 characters without surrounding spaces.")
            code=text(payload.get("code"),100)
            row=db.execute("UPDATE patient_profile SET recovery=NULL WHERE recovery=? AND "
                           "patient_id=(SELECT id FROM patient WHERE username=?) RETURNING patient_id",
                           (token_hash(code),username)).fetchone()
            if not row:
                raise ValueError("Invalid username or recovery code.")
            salt=secrets.token_bytes(16)
            verifier=hashlib.scrypt(password.encode(),salt=salt,n=32768,r=8,p=1,maxmem=67108864)
            db.execute("UPDATE patient SET salt=?,verifier=? WHERE id=?",(salt,verifier,row[0]))
            db.execute("DELETE FROM session WHERE patient_id=?",(row[0],))
            return {"reset":True}
        if action in ("login","register","logout"):
            db.execute("DELETE FROM session WHERE digest=?",(key,))
            result={"cookie":"" if action=="logout" else authenticate(db,action,payload)}
            if action=="register":
                uid=db.execute("SELECT patient_id FROM session WHERE digest=?",(token_hash(result["cookie"]),)).fetchone()[0]
                profile(db,uid,payload)
                result["recovery_code"]=issue_code(db,uid)
            return result
        user=db.execute("SELECT patient.id,username,role FROM session JOIN patient ON patient.id=session.patient_id WHERE digest=?",(key,)).fetchone()
        doctors=[dict(r) for r in db.execute("SELECT id,name,clinic,specialization FROM doctor WHERE active")]
        if action=="me":
            return {"user":dict(user) if user else None,"doctors":doctors}
        if not user:
            raise PermissionError("Sign in first.")
        uid=user["id"]
        if action=="profile":
            return profile(db,uid,payload if payload.get("save") is True else None)
        if action=="recovery":
            record=db.execute("SELECT salt,verifier FROM patient WHERE id=?",(uid,)).fetchone()
            supplied=payload.get("password")
            if not isinstance(supplied,str) or len(supplied)>256 or not hmac.compare_digest(
                    hashlib.scrypt(supplied.encode(),salt=record[0],n=32768,r=8,p=1,maxmem=67108864),record[1]):
                raise ValueError("Check your current password.")
            return {"recovery_code":issue_code(db,uid)}
        if action=="history":
            records=[]
            for row in db.execute("SELECT * FROM prescription WHERE patient_id=? ORDER BY id DESC LIMIT 100",(uid,)):
                items=[]
                for item in db.execute("SELECT id,evidence,review_state FROM prescription_item WHERE prescription_id=?",(row["id"],)):
                    changes=[dict(a) for a in db.execute("SELECT label,created FROM correction WHERE item_id=? ORDER BY id",(item["id"],))]
                    items.append(dict(id=item["id"],evidence=json.loads(item["evidence"]),changes=changes))
                records.append(dict(row,items=items))
            return {"records":records}
        if action=="save":
            items=payload.get("items")
            if payload.get("consent") is not True or not isinstance(items,list) or not 1<=len(items)<=100:
                raise ValueError("Choose to save 1–100 readings.")
            doctor=payload.get("doctor") or None
            if doctor and doctor not in [d["id"] for d in doctors]:
                raise ValueError("Unknown doctor")
            issue=payload.get("issued_on") or None
            if issue is not None:
                if not isinstance(issue,str) or not re.fullmatch(r"\d{4}-\d{2}-\d{2}",issue):
                    raise ValueError("Enter the written issue date as a calendar date.")
                issue=date.fromisoformat(issue).isoformat()
            rid=db.execute("INSERT INTO prescription(patient_id,doctor_id,issued_on) VALUES(?,?,?)",
                           (uid,doctor,issue)).lastrowid
            for item in items:
                evidence={k:item.get(k) for k in ("raw_text","secondary","page","box","fields","field_spans","item_id","page_id","instruction_scope","ocr_hypotheses","candidate","status","versions","field_review","pdf_check","dimensions","rotation","source","product_candidate","selection","selectionCatalog","originalBox","name_only","check_method","possibleInstructions","context_readings","user_instruction")}
                contexts=evidence.get("context_readings") or []
                if not isinstance(contexts,list) or len(contexts)>4 or any(
                        not isinstance(c,dict) or not isinstance(c.get("raw_text"),str) for c in contexts):
                    raise ValueError("Invalid context evidence")
                instruction=evidence.get("user_instruction")
                if instruction is not None:
                    if not isinstance(instruction,dict):
                        raise ValueError("Invalid instruction")
                    evidence["user_instruction"]={"text":text(instruction.get("text"),256),"review_required":True}
                notes=evidence.get("possibleInstructions")
                if notes is not None and (not isinstance(notes,list) or len(notes)>1 or
                        any(not isinstance(note,dict) or not isinstance(note.get("raw_text"),str) for note in notes)):
                    raise ValueError("Invalid instruction evidence")
                encoded=json.dumps(evidence,allow_nan=False)
                if len(encoded)>8192 or not isinstance(evidence["fields"],dict):
                    raise ValueError("Invalid evidence")
                # Browser input cannot establish a verified product or professional review.
                iid=db.execute("INSERT INTO prescription_item(prescription_id,original,dose,frequency,duration,route,evidence,review_state) VALUES(?,?,?,?,?,?,?,?)",
                    (rid,text(item.get("raw_text") or "[unreadable]",1024),
                     *(json.dumps(evidence["fields"].get(k)) for k in ("dose","frequency","duration","route")),encoded,"review required")).lastrowid
                if item.get("correction"):
                    correct(db,uid,iid,item["correction"])
            return {"saved":rid}
        if action=="delete":
            if not db.execute("DELETE FROM prescription WHERE id=? AND patient_id=?",(payload["id"],uid)).rowcount:
                raise PermissionError("Record unavailable.")
            return {"deleted":True}
        if action=="correct":
            correct(db,uid,payload["id"],payload["label"])
            return {"saved":True}
        if user["role"]!="admin":
            raise PermissionError("Admin access required.")
        if action=="doctor":
            specialization=payload.get("specialization") or None
            if specialization is not None:
                specialization=text(specialization)
            if payload.get("id"):
                db.execute("UPDATE doctor SET name=?,clinic=?,specialization=?,active=? WHERE id=?",
                           (text(payload["name"]),text(payload["clinic"]),specialization,int(payload.get("active") is True),payload["id"]))
            else:
                db.execute("INSERT INTO doctor(name,clinic,specialization) VALUES(?,?,?)",(text(payload["name"]),text(payload["clinic"]),specialization))
        elif action=="toggle":
            if payload["kind"] not in ("product","source"):
                raise ValueError("Invalid record.")
            db.execute("UPDATE "+payload["kind"]+" SET enabled=? WHERE id=?",(int(payload["enabled"] is True),payload["id"]))
        elif action!="admin":
            raise LookupError
        return {table:[dict(r) for r in db.execute(f"SELECT id,enabled FROM {table}")] for table in ("source","product")}


def correct(db,uid,iid,label):
    if not db.execute("SELECT 1 FROM prescription_item i JOIN prescription p ON p.id=i.prescription_id WHERE i.id=? AND p.patient_id=?",(iid,uid)).fetchone():
        raise PermissionError("Record unavailable.")
    db.execute("INSERT INTO correction(item_id,actor,label) VALUES(?,?,?)",(iid,uid,text(label)))
    db.execute("UPDATE prescription_item SET review_state='user corrected', product_id=NULL WHERE id=?",(iid,))
