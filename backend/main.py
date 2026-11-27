import os
import sqlite3
import hashlib
import secrets

from fastapi import FastAPI, HTTPException, Header
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel

BASE = os.path.dirname(os.path.abspath(__file__))
DB_PATH = os.path.join(BASE, "skillswap.db")

app = FastAPI(title="SkillSwap")


def db():
    con = sqlite3.connect(DB_PATH)
    con.row_factory = sqlite3.Row
    return con


def init_db():
    con = db()
    con.executescript("""
    CREATE TABLE IF NOT EXISTS users (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        name TEXT NOT NULL,
        email TEXT NOT NULL UNIQUE,
        password_hash TEXT NOT NULL,
        salt TEXT NOT NULL,
        bio TEXT DEFAULT '',
        token TEXT
    );
    CREATE TABLE IF NOT EXISTS skills (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        user_id INTEGER NOT NULL,
        name TEXT NOT NULL,
        kind TEXT NOT NULL CHECK (kind IN ('teach', 'learn')),
        UNIQUE (user_id, name, kind)
    );
    CREATE TABLE IF NOT EXISTS requests (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        from_id INTEGER NOT NULL,
        to_id INTEGER NOT NULL,
        skill TEXT NOT NULL,
        message TEXT DEFAULT '',
        status TEXT NOT NULL DEFAULT 'pending',
        created TEXT DEFAULT CURRENT_TIMESTAMP
    );
    """)
    con.commit()
    con.close()


init_db()


def hash_pw(password, salt):
    return hashlib.pbkdf2_hmac("sha256", password.encode(), salt.encode(), 100000).hex()


def current_user(authorization):
    token = (authorization or "").replace("Bearer ", "").strip()
    if not token:
        raise HTTPException(401, "Please log in")
    con = db()
    user = con.execute("SELECT * FROM users WHERE token = ?", (token,)).fetchone()
    con.close()
    if not user:
        raise HTTPException(401, "Session expired, log in again")
    return user


# ---------- request bodies ----------

class RegisterIn(BaseModel):
    name: str
    email: str
    password: str


class LoginIn(BaseModel):
    email: str
    password: str


class SkillIn(BaseModel):
    name: str
    kind: str


class SwapIn(BaseModel):
    to_id: int
    skill: str
    message: str = ""


class RespondIn(BaseModel):
    action: str


class BioIn(BaseModel):
    bio: str


# ---------- auth ----------

@app.post("/api/register")
def register(data: RegisterIn):
    name, email = data.name.strip(), data.email.strip().lower()
    if not name or "@" not in email:
        raise HTTPException(400, "Enter a valid name and email")
    if len(data.password) < 6:
        raise HTTPException(400, "Password must be at least 6 characters")
    salt = secrets.token_hex(8)
    token = secrets.token_hex(24)
    con = db()
    try:
        con.execute(
            "INSERT INTO users (name, email, password_hash, salt, token) VALUES (?,?,?,?,?)",
            (name, email, hash_pw(data.password, salt), salt, token),
        )
        con.commit()
    except sqlite3.IntegrityError:
        raise HTTPException(400, "That email is already registered")
    finally:
        con.close()
    return {"token": token}


@app.post("/api/login")
def login(data: LoginIn):
    con = db()
    user = con.execute("SELECT * FROM users WHERE email = ?", (data.email.strip().lower(),)).fetchone()
    if not user or user["password_hash"] != hash_pw(data.password, user["salt"]):
        con.close()
        raise HTTPException(401, "Wrong email or password")
    token = secrets.token_hex(24)
    con.execute("UPDATE users SET token = ? WHERE id = ?", (token, user["id"]))
    con.commit()
    con.close()
    return {"token": token}


@app.get("/api/me")
def me(authorization: str = Header(None)):
    u = current_user(authorization)
    return {"id": u["id"], "name": u["name"], "email": u["email"], "bio": u["bio"]}


@app.put("/api/me")
def update_bio(data: BioIn, authorization: str = Header(None)):
    u = current_user(authorization)
    con = db()
    con.execute("UPDATE users SET bio = ? WHERE id = ?", (data.bio.strip()[:200], u["id"]))
    con.commit()
    con.close()
    return {"ok": True}


# ---------- skills ----------

@app.get("/api/skills")
def my_skills(authorization: str = Header(None)):
    u = current_user(authorization)
    con = db()
    rows = con.execute("SELECT id, name, kind FROM skills WHERE user_id = ? ORDER BY name", (u["id"],)).fetchall()
    con.close()
    return [dict(r) for r in rows]


@app.post("/api/skills")
def add_skill(data: SkillIn, authorization: str = Header(None)):
    u = current_user(authorization)
    name = " ".join(data.name.lower().split())
    if not name or len(name) > 40:
        raise HTTPException(400, "Skill name should be 1-40 characters")
    if data.kind not in ("teach", "learn"):
        raise HTTPException(400, "Kind must be teach or learn")
    con = db()
    try:
        con.execute("INSERT INTO skills (user_id, name, kind) VALUES (?,?,?)", (u["id"], name, data.kind))
        con.commit()
    except sqlite3.IntegrityError:
        raise HTTPException(400, "You already added that skill")
    finally:
        con.close()
    return {"ok": True}


@app.delete("/api/skills/{skill_id}")
def delete_skill(skill_id: int, authorization: str = Header(None)):
    u = current_user(authorization)
    con = db()
    con.execute("DELETE FROM skills WHERE id = ? AND user_id = ?", (skill_id, u["id"]))
    con.commit()
    con.close()
    return {"ok": True}


# ---------- matching ----------

@app.get("/api/matches")
def matches(authorization: str = Header(None)):
    u = current_user(authorization)
    con = db()
    mine = con.execute("SELECT name, kind FROM skills WHERE user_id = ?", (u["id"],)).fetchall()
    my_teach = {r["name"] for r in mine if r["kind"] == "teach"}
    my_learn = {r["name"] for r in mine if r["kind"] == "learn"}

    others = con.execute("SELECT id, name, bio FROM users WHERE id != ?", (u["id"],)).fetchall()
    result = []
    for o in others:
        rows = con.execute("SELECT name, kind FROM skills WHERE user_id = ?", (o["id"],)).fetchall()
        their_teach = {r["name"] for r in rows if r["kind"] == "teach"}
        their_learn = {r["name"] for r in rows if r["kind"] == "learn"}

        they_teach_me = sorted(their_teach & my_learn)
        i_teach_them = sorted(my_teach & their_learn)
        if not they_teach_me and not i_teach_them:
            continue
        result.append({
            "id": o["id"],
            "name": o["name"],
            "bio": o["bio"],
            "they_teach_me": they_teach_me,
            "i_teach_them": i_teach_them,
            "mutual": bool(they_teach_me and i_teach_them),
        })
    con.close()
    # mutual swaps first, then by how many skills overlap
    result.sort(key=lambda m: (m["mutual"], len(m["they_teach_me"]) + len(m["i_teach_them"])), reverse=True)
    return result


# ---------- swap requests ----------

@app.post("/api/requests")
def send_request(data: SwapIn, authorization: str = Header(None)):
    u = current_user(authorization)
    if data.to_id == u["id"]:
        raise HTTPException(400, "You can't send a request to yourself")
    con = db()
    if not con.execute("SELECT 1 FROM users WHERE id = ?", (data.to_id,)).fetchone():
        con.close()
        raise HTTPException(404, "User not found")
    dup = con.execute(
        "SELECT 1 FROM requests WHERE from_id=? AND to_id=? AND skill=? AND status='pending'",
        (u["id"], data.to_id, data.skill),
    ).fetchone()
    if dup:
        con.close()
        raise HTTPException(400, "You already have a pending request for this skill")
    con.execute(
        "INSERT INTO requests (from_id, to_id, skill, message) VALUES (?,?,?,?)",
        (u["id"], data.to_id, data.skill, data.message.strip()[:200]),
    )
    con.commit()
    con.close()
    return {"ok": True}


@app.get("/api/requests")
def list_requests(authorization: str = Header(None)):
    u = current_user(authorization)
    con = db()
    rows = con.execute("""
        SELECT r.*, o.name AS other_name, o.email AS other_email
        FROM requests r
        JOIN users o ON o.id = CASE WHEN r.from_id = ? THEN r.to_id ELSE r.from_id END
        WHERE r.from_id = ? OR r.to_id = ?
        ORDER BY r.id DESC
    """, (u["id"], u["id"], u["id"])).fetchall()
    con.close()
    out = []
    for r in rows:
        out.append({
            "id": r["id"],
            "direction": "outgoing" if r["from_id"] == u["id"] else "incoming",
            "other_name": r["other_name"],
            # email is only shared once the request is accepted
            "other_email": r["other_email"] if r["status"] == "accepted" else None,
            "skill": r["skill"],
            "message": r["message"],
            "status": r["status"],
        })
    return out


@app.post("/api/requests/{req_id}/respond")
def respond(req_id: int, data: RespondIn, authorization: str = Header(None)):
    u = current_user(authorization)
    if data.action not in ("accept", "decline"):
        raise HTTPException(400, "Action must be accept or decline")
    con = db()
    r = con.execute("SELECT * FROM requests WHERE id = ?", (req_id,)).fetchone()
    if not r or r["to_id"] != u["id"]:
        con.close()
        raise HTTPException(404, "Request not found")
    if r["status"] != "pending":
        con.close()
        raise HTTPException(400, "Already answered")
    status = "accepted" if data.action == "accept" else "declined"
    con.execute("UPDATE requests SET status = ? WHERE id = ?", (status, req_id))
    con.commit()
    con.close()
    return {"status": status}


# frontend is served from the same server, keep this last
app.mount("/", StaticFiles(directory=os.path.join(BASE, "..", "frontend"), html=True), name="frontend")
