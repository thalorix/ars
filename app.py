from fastapi import FastAPI, File, UploadFile, HTTPException, Header, Depends, Query, WebSocket, WebSocketDisconnect, Response, Response
from fastapi.responses import FileResponse, HTMLResponse
from fastapi.middleware.cors import CORSMiddleware
from fastapi.staticfiles import StaticFiles
import os, json, datetime, hashlib, secrets, re, asyncio
from mutagen.mp3 import MP3
from mutagen.flac import FLAC
from mutagen.oggvorbis import OggVorbis

app = FastAPI(title="Radio dell Arte - Stanze")
app.add_middleware(CORSMiddleware, allow_origins=["*"], allow_methods=["*"], allow_headers=["*"])

# Render: se esiste /data (disco persistente), usa quello
_DATA = "/data" if os.path.exists("/data") else "."
UPLOAD_DIR = os.path.join(_DATA, "uploads")
BACKUP_DIR = os.path.join(_DATA, "backups")
USERS_FILE = os.path.join(_DATA, "users.json")
SESSIONS_FILE = os.path.join(_DATA, "sessions.json")
CHANNELS_FILE = os.path.join(_DATA, "channels.json")
ROTATION_FILE = "rotations.json"
METADATA_FILE = os.path.join(_DATA, "metadata.json")
OWNER_EMAIL = "matteo@radioarte.it"
OWNER_PASS = "arte2026"

os.makedirs(UPLOAD_DIR, exist_ok=True)
os.makedirs(BACKUP_DIR, exist_ok=True)
app.mount("/uploads", StaticFiles(directory=UPLOAD_DIR), name="uploads")

# Service worker e favicon nella root
@app.get("/service-worker.js")
def service_worker():
    from fastapi.responses import PlainTextResponse
    try:
        with open(os.path.join(os.path.dirname(__file__), "service-worker.js"), "r") as f:
            return PlainTextResponse(f.read(), media_type="application/javascript")
    except:
        return PlainTextResponse("// SW non disponibile", media_type="application/javascript")

MIME = {"mp3": "audio/mpeg", "wav": "audio/wav", "ogg": "audio/ogg", "m4a": "audio/mp4",
        "aac": "audio/aac", "flac": "audio/flac", "opus": "audio/opus", "webm": "audio/webm",
        "aiff": "audio/aiff", "mp4": "video/mp4"}

def load(f, default):
    if os.path.exists(f):
        with open(f) as fp: return json.load(fp)
    return default

def save(f, data):
    with open(f, "w") as fp: json.dump(data, fp)

def hash_pw(pw):
    salt = secrets.token_hex(16)
    h = hashlib.pbkdf2_hmac("sha256", pw.encode(), salt.encode(), 100000)
    return salt + "$" + h.hex()

def check_pw(pw, stored):
    try:
        salt, h = stored.split("$")
        return hashlib.pbkdf2_hmac("sha256", pw.encode(), salt.encode(), 100000).hex() == h
    except: return False

def valid_email(e): return re.match(r"^[^@\s]+@[^@\s]+\.[^@\s]+$", e)
def valid_cid(c): return re.match(r"^[a-z0-9_]+$", c)

def extract_metadata(filepath):
    try:
        if filepath.endswith(".mp3"):
            a = MP3(filepath)
            if a.tags:
                return {"title": str(a.tags.get("TIT2", "Sconosciuto")),
                        "artist": str(a.tags.get("TPE1", "Sconosciuto")),
                        "duration": int(a.info.length)}
        elif filepath.endswith(".flac"):
            a = FLAC(filepath)
            return {"title": a.get("title", ["Sconosciuto"])[0],
                    "artist": a.get("artist", ["Sconosciuto"])[0],
                    "duration": int(a.info.length)}
        elif filepath.endswith(".ogg"):
            a = OggVorbis(filepath)
            return {"title": a.get("title", ["Sconosciuto"])[0],
                    "artist": a.get("artist", ["Sconosciuto"])[0],
                    "duration": int(a.info.length)}
    except Exception as e:
        print(f"Meta err: {e}")
    return {"title": os.path.basename(filepath), "artist": "Sconosciuto", "duration": 0}

def seed():
    users = load(USERS_FILE, [])
    if not any(u["email"] == OWNER_EMAIL for u in users):
        users.append({"id": "owner1", "nome": "Matteo", "email": OWNER_EMAIL,
                      "pass": hash_pw(OWNER_PASS), "ruolo": "owner",
                      "registrato": datetime.datetime.now().isoformat()})
        save(USERS_FILE, users)
    if not os.path.exists(CHANNELS_FILE):
        save(CHANNELS_FILE, [{"id": "arte_visiva", "nome": "Arte Visiva", "freq": "98.5"},
                             {"id": "letteratura", "nome": "Letteratura", "freq": "101.2"}])
seed()

def get_user(x_token: str = Header(None), token: str = Query(None)):
    actual = x_token or token
    if not actual or actual == "undefined": return None
    sessions = load(SESSIONS_FILE, {})
    if actual not in sessions: return None
    uid = sessions[actual]["user_id"]
    for u in load(USERS_FILE, []):
        if u["id"] == uid: return u
    return None

def require_user(x_token: str = Header(None), token: str = Query(None)):
    u = get_user(x_token, token)
    if not u: raise HTTPException(401, "Sessione scaduta")
    return u

def require_owner(u: dict = Depends(require_user)):
    if u["ruolo"] != "owner": raise HTTPException(403, "Solo Owner")
    return u

# ==========================================
# MOTORE STANZE: sincronizzazione temporale
# ==========================================
def get_room_state(channel_id):
    """Ritorna lo stato della stanza: quale brano, a che secondo, quanti utenti"""
    rots = load(ROTATION_FILE, {})
    rot = rots.get(channel_id)
    if not rot or not rot.get("files"):
        return {"active": False, "listeners": len(room_users.get(channel_id, []))}
    
    now = datetime.datetime.now().timestamp()
    elapsed_total = now - rot["last_switch"]
    interval = rot["interval"]
    files = rot["files"]
    
    # Quale brano e' in onda ORA (deterministico)
    steps = int(elapsed_total // interval)
    idx = (rot["index"] + steps) % len(files)
    current_file = files[idx]
    
    # Da quanti secondi e' iniziato QUESTO brano
    track_start = rot["last_switch"] + steps * interval
    elapsed_in_track = now - track_start
    remaining = interval - elapsed_in_track
    
    meta = load(METADATA_FILE, {}).get(current_file, {})
    
    return {
        "active": True,
        "filename": current_file,
        "url": "/uploads/" + current_file,
        "elapsed_in_track": round(elapsed_in_track, 2),
        "track_duration": interval,
        "remaining": round(remaining, 2),
        "metadata": meta,
        "listeners": len(room_users.get(channel_id, [])),
        "position": idx,
        "total": len(files)
    }

# ==========================================
# PRESENCE: WebSocket per chi e' nella stanza
# ==========================================
room_users = {}  # channel_id -> list of {"nome": ..., "ws": ...}

class RoomManager:
    def __init__(self):
        self.active = {}  # ws -> (channel, nome)
    
    async def join(self, channel_id: str, nome: str, ws: WebSocket):
        if channel_id not in room_users:
            room_users[channel_id] = []
        room_users[channel_id].append({"nome": nome, "ws": ws})
        self.active[ws] = (channel_id, nome)
        await self.broadcast(channel_id, {"type": "presence", "listeners": self.get_listeners(channel_id)})
    
    def leave(self, ws: WebSocket):
        if ws in self.active:
            channel_id, nome = self.active.pop(ws)
            if channel_id in room_users:
                room_users[channel_id] = [u for u in room_users[channel_id] if u["ws"] != ws]
                asyncio.create_task(self.broadcast(channel_id, {"type": "presence", "listeners": self.get_listeners(channel_id)}))
    
    def get_listeners(self, channel_id):
        return [u["nome"] for u in room_users.get(channel_id, [])]
    
    async def broadcast(self, channel_id, data):
        if channel_id not in room_users: return
        msg = json.dumps(data)
        dead = []
        for u in room_users[channel_id]:
            try:
                await u["ws"].send_text(msg)
            except:
                dead.append(u["ws"])
        for d in dead:
            self.leave(d)

manager = RoomManager()

# ==========================================
# PAGINE
# ==========================================
@app.get("/", response_class=HTMLResponse)
def home(): return open(os.path.join(os.path.dirname(__file__), "home.html"), encoding="utf-8").read()

@app.get("/rooms", response_class=HTMLResponse)
def rooms_page(): return open(os.path.join(os.path.dirname(__file__), "rooms.html"), encoding="utf-8").read()

@app.get("/radio", response_class=HTMLResponse)
def radio_page(): return open(os.path.join(os.path.dirname(__file__), "radio.html"), encoding="utf-8").read()

@app.get("/admin", response_class=HTMLResponse)
def admin_page(u: dict = Depends(require_owner)): return open(os.path.join(os.path.dirname(__file__), "admin.html"), encoding="utf-8").read()

# ==========================================
# AUTH API
# ==========================================
@app.post("/api/register")
def register(nome: str, email: str, password: str, consenso: bool = False):
    if not nome.strip() or len(password) < 6 or not valid_email(email) or not consenso:
        raise HTTPException(400, "Dati non validi")
    users = load(USERS_FILE, [])
    if any(u["email"] == email for u in users): raise HTTPException(400, "Email gia registrata")
    users.append({"id": secrets.token_hex(8), "nome": nome.strip()[:50], "email": email,
                  "pass": hash_pw(password), "ruolo": "user", "registrato": datetime.datetime.now().isoformat()})
    save(USERS_FILE, users)
    return {"message": "Registrazione riuscita"}

@app.post("/api/login")
def login(email: str, password: str):
    for u in load(USERS_FILE, []):
        if u["email"] == email and check_pw(password, u["pass"]):
            token = secrets.token_hex(32)
            s = load(SESSIONS_FILE, {})
            s[token] = {"user_id": u["id"], "created": datetime.datetime.now().isoformat()}
            save(SESSIONS_FILE, s)
            return {"token": token, "ruolo": u["ruolo"], "nome": u["nome"]}
    raise HTTPException(401, "Credenziali errate")

@app.get("/api/me")
def me(u: dict = Depends(require_user)):
    return {"nome": u["nome"], "email": u["email"], "ruolo": u["ruolo"]}

@app.post("/api/logout")
def logout(x_token: str = Header(None), token: str = Query(None)):
    s = load(SESSIONS_FILE, {}); s.pop(x_token or token, None); save(SESSIONS_FILE, s)
    return {"message": "OK"}

@app.get("/api/export")
def export(u: dict = Depends(require_user)):
    return {"nome": u["nome"], "email": u["email"], "ruolo": u["ruolo"], "registrato": u["registrato"]}

# ==========================================
# STANZE API (ex canali)
# ==========================================
@app.get("/api/rooms")
def rooms():
    """Lista stanze con stato live"""
    chs = load(CHANNELS_FILE, [])
    result = []
    for c in chs:
        state = get_room_state(c["id"])
        result.append({
            "id": c["id"], "nome": c["nome"], "freq": c["freq"],
            "active": state.get("active", False),
            "listeners": state.get("listeners", 0),
            "now_playing": state.get("metadata", {}).get("title", "Silenzio") if state.get("active") else "Silenzio",
            "artist": state.get("metadata", {}).get("artist", "") if state.get("active") else ""
        })
    return {"rooms": result}

@app.get("/api/room/{channel_id}/state")
def room_state(channel_id: str):
    """Stato preciso della stanza per il player (sincronizzazione)"""
    state = get_room_state(channel_id)
    if not state.get("active"):
        return {"active": False, "message": "Stanza vuota, nessun loop attivo"}
    return state

@app.post("/api/admin/rooms")
def create_room(channel_id: str, nome: str, freq: str, u: dict = Depends(require_owner)):
    if not valid_cid(channel_id): raise HTTPException(400, "ID non valido")
    chs = load(CHANNELS_FILE, [])
    if any(c["id"] == channel_id for c in chs): raise HTTPException(400, "ID gia esistente")
    chs.append({"id": channel_id, "nome": nome.strip(), "freq": freq.strip()})
    save(CHANNELS_FILE, chs)
    return {"message": "Stanza creata"}

@app.delete("/api/admin/rooms/{channel_id}")
def delete_room(channel_id: str, u: dict = Depends(require_owner)):
    if channel_id in ["arte_visiva", "letteratura"]: raise HTTPException(400, "Stanza di default non eliminabile")
    chs = [c for c in load(CHANNELS_FILE, []) if c["id"] != channel_id]
    save(CHANNELS_FILE, chs)
    rots = load(ROTATION_FILE, {}); rots.pop(channel_id, None); save(ROTATION_FILE, rots)
    return {"message": "Stanza eliminata"}

# Alias per compatibilita admin attuale
@app.get("/api/channels")
def channels(): return load(CHANNELS_FILE, [])

@app.post("/api/admin/channels")
def create_channel(channel_id: str, nome: str, freq: str, u: dict = Depends(require_owner)):
    return create_room(channel_id, nome, freq, u)

@app.delete("/api/admin/channels/{channel_id}")
def delete_channel(channel_id: str, u: dict = Depends(require_owner)):
    return delete_room(channel_id, u)

# ==========================================
# FILE API
# ==========================================
@app.get("/api/admin/files")
def files(u: dict = Depends(require_owner)):
    return {"files": sorted([f for f in os.listdir(UPLOAD_DIR) if os.path.isfile(os.path.join(UPLOAD_DIR, f))])}

@app.post("/api/admin/upload")
async def upload(channel: str, file: UploadFile = File(...), u: dict = Depends(require_owner)):
    chs = load(CHANNELS_FILE, [])
    if not any(c["id"] == channel for c in chs): raise HTTPException(400, "Stanza non valida")
    fn = datetime.datetime.now().strftime("%Y%m%d_%H%M%S") + "_" + file.filename
    filepath = os.path.join(UPLOAD_DIR, fn)
    with open(filepath, "wb") as b: b.write(await file.read())
    meta = extract_metadata(filepath)
    metadata = load(METADATA_FILE, {}); metadata[fn] = meta; save(METADATA_FILE, metadata)
    return {"filename": fn, "metadata": meta, "message": "Caricato"}

@app.delete("/api/admin/files/{filename:path}")
def delete_file(filename: str, u: dict = Depends(require_owner)):
    if ".." in filename or "/" in filename: raise HTTPException(400, "Nome non valido")
    fp = os.path.join(UPLOAD_DIR, filename)
    if not os.path.exists(fp): raise HTTPException(404, "Non trovato")
    os.remove(fp)
    rots = load(ROTATION_FILE, {})
    for ch in rots: rots[ch]["files"] = [f for f in rots[ch]["files"] if f != filename]
    save(ROTATION_FILE, rots)
    meta = load(METADATA_FILE, {}); meta.pop(filename, None); save(METADATA_FILE, meta)
    return {"message": "Eliminato"}

# ==========================================
# LOOP API (playlist stanza)
# ==========================================
@app.get("/api/admin/loops")
def get_loops(u: dict = Depends(require_owner)): return load(ROTATION_FILE, {})

@app.post("/api/admin/set-loop")
def set_loop(channel: str, files: str, interval: int, u: dict = Depends(require_owner)):
    fl = json.loads(files)
    if not fl: raise HTTPException(400, "Lista vuota")
    if not valid_cid(channel): raise HTTPException(400, "Stanza errata")
    rots = load(ROTATION_FILE, {})
    rots[channel] = {"files": fl, "index": 0, "interval": max(10, interval),
                     "last_switch": datetime.datetime.now().timestamp()}
    save(ROTATION_FILE, rots)
    return {"message": "Stanza '" + channel + "' ora trasmette " + str(len(fl)) + " file in loop"}

@app.delete("/api/admin/loop/{channel}")
def stop_loop(channel: str, u: dict = Depends(require_owner)):
    rots = load(ROTATION_FILE, {}); rots.pop(channel, None); save(ROTATION_FILE, rots)
    return {"message": "Stanza fermata"}

# ==========================================
# PRESENCE: WebSocket per stanza
# ==========================================
@app.websocket("/ws/room/{channel_id}")
async def room_ws(ws: WebSocket, channel_id: str, nome: str = "Anonimo"):
    await ws.accept()
    await manager.join(channel_id, nome, ws)
    try:
        while True:
            data = await ws.receive_text()
            # Heartbeat
            if data == "ping":
                await ws.send_text(json.dumps({"type": "pong"}))
    except WebSocketDisconnect:
        manager.leave(ws)

@app.get("/favicon.ico")
def favicon(): return Response(status_code=204)


@app.get("/home.html", response_class=HTMLResponse)
def home_html(): return open(os.path.join(os.path.dirname(__file__), "home.html"), encoding="utf-8").read()

@app.get("/rooms.html", response_class=HTMLResponse)
def rooms_html(): return open(os.path.join(os.path.dirname(__file__), "rooms.html"), encoding="utf-8").read()

@app.get("/radio.html", response_class=HTMLResponse)
def radio_html(): return open(os.path.join(os.path.dirname(__file__), "radio.html"), encoding="utf-8").read()

@app.get("/admin.html", response_class=HTMLResponse)
def admin_html(): return open(os.path.join(os.path.dirname(__file__), "admin.html"), encoding="utf-8").read()


@app.get("/api/health")
def health():
    return {"status": "ok", "time": datetime.datetime.now().isoformat()}

if __name__ == "__main__":
    import uvicorn
    print("\n" + "=" * 55)
    print("  RADIO DELL'ARTE - STANZE")
    print("  LOBBY : http://127.0.0.1:8000/rooms")
    print("  OWNER : matteo@radioarte.it / arte2026")
    print("=" * 55 + "\n")
    uvicorn.run(app, host="127.0.0.1", port=8000)
