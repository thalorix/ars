from fastapi import FastAPI, File, UploadFile, HTTPException, Header, Depends, Query
from fastapi.responses import FileResponse, HTMLResponse
from fastapi.middleware.cors import CORSMiddleware
from fastapi.staticfiles import StaticFiles
import os, json, datetime, hashlib, secrets, re, subprocess, shutil
from mutagen.id3 import ID3, TIT2, TPE1, TALB
from mutagen.mp3 import MP3
from mutagen.flac import FLAC
from mutagen.oggvorbis import OggVorbis

app = FastAPI(title="Radio dell'Arte Pro")
app.add_middleware(CORSMiddleware, allow_origins=["*"], allow_methods=["*"], allow_headers=["*"])

import os as _os
UPLOAD_DIR = _os.environ.get("RENDER_DISK_PATH", "/data") + "/uploads" if _os.path.exists("/data") else "uploads"
BACKUP_DIR = _os.environ.get("RENDER_DISK_PATH", "/data") + "/backups" if _os.path.exists("/data") else "backups"
_os.makedirs(UPLOAD_DIR, exist_ok=True)
_os.makedirs(BACKUP_DIR, exist_ok=True)
BACKUP_DIR = "backups"
USERS_FILE = "users.json"
SESSIONS_FILE = "sessions.json"
SCHEDULE_FILE = "schedule.json"
CHANNELS_FILE = "channels.json"
ROTATION_FILE = "rotations.json"
METADATA_FILE = "metadata.json"
OWNER_EMAIL = "matteo@radioarte.it"
OWNER_PASS = "arte2026"

os.makedirs(UPLOAD_DIR, exist_ok=True)
os.makedirs(BACKUP_DIR, exist_ok=True)
app.mount("/uploads", StaticFiles(directory=UPLOAD_DIR), name="uploads")  # Render: /data/uploads

MIME = {"mp3": "audio/mpeg", "wav": "audio/wav", "ogg": "audio/ogg", "m4a": "audio/mp4",
        "aac": "audio/aac", "flac": "audio/flac", "opus": "audio/opus", "webm": "audio/webm",
        "wma": "audio/x-ms-wma", "aiff": "audio/aiff", "mp4": "video/mp4"}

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
    """Estrae metadati ID3/tag da file audio"""
    try:
        if filepath.endswith(".mp3"):
            audio = MP3(filepath)
            tags = audio.tags
            if tags:
                return {
                    "title": str(tags.get("TIT2", "Sconosciuto")),
                    "artist": str(tags.get("TPE1", "Sconosciuto")),
                    "album": str(tags.get("TALB", ""))
                }
        elif filepath.endswith(".flac"):
            audio = FLAC(filepath)
            return {
                "title": audio.get("title", ["Sconosciuto"])[0],
                "artist": audio.get("artist", ["Sconosciuto"])[0],
                "album": audio.get("album", [""])[0]
            }
        elif filepath.endswith(".ogg"):
            audio = OggVorbis(filepath)
            return {
                "title": audio.get("title", ["Sconosciuto"])[0],
                "artist": audio.get("artist", ["Sconosciuto"])[0],
                "album": audio.get("album", [""])[0]
            }
    except Exception as e:
        print(f"Errore metadati {filepath}: {e}")
    return {"title": os.path.basename(filepath), "artist": "Sconosciuto", "album": ""}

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
    if not actual: return None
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

def get_current_loop(channel_id):
    rots = load(ROTATION_FILE, {})
    rot = rots.get(channel_id)
    if not rot or not rot.get("files"): return None
    now = datetime.datetime.now().timestamp()
    elapsed = now - rot["last_switch"]
    steps = int(elapsed // rot["interval"])
    idx = (rot["index"] + steps) % len(rot["files"])
    return rot["files"][idx]

@app.get("/", response_class=HTMLResponse)
def home(): return open("home.html", encoding="utf-8").read()

@app.get("/radio", response_class=HTMLResponse)
def radio_page(u: dict = Depends(require_user)): return open("radio.html", encoding="utf-8").read()

@app.get("/admin", response_class=HTMLResponse)
def admin_page(u: dict = Depends(require_owner)): return open("admin.html", encoding="utf-8").read()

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

@app.get("/api/channels")
def channels(): return load(CHANNELS_FILE, [])

@app.post("/api/admin/channels")
def create_channel(channel_id: str, nome: str, freq: str, u: dict = Depends(require_owner)):
    if not valid_cid(channel_id): raise HTTPException(400, "ID non valido")
    chs = load(CHANNELS_FILE, [])
    if any(c["id"] == channel_id for c in chs): raise HTTPException(400, "ID gia esistente")
    chs.append({"id": channel_id, "nome": nome.strip(), "freq": freq.strip()})
    save(CHANNELS_FILE, chs)
    return {"message": "Canale creato"}

@app.delete("/api/admin/channels/{channel_id}")
def delete_channel(channel_id: str, u: dict = Depends(require_owner)):
    if channel_id in ["arte_visiva", "letteratura"]: raise HTTPException(400, "Canale default non eliminabile")
    chs = [c for c in load(CHANNELS_FILE, []) if c["id"] != channel_id]
    save(CHANNELS_FILE, chs)
    rots = load(ROTATION_FILE, {}); rots.pop(channel_id, None); save(ROTATION_FILE, rots)
    return {"message": "Canale eliminato"}

@app.get("/api/admin/files")
def files(u: dict = Depends(require_owner)):
    return {"files": sorted([f for f in os.listdir(UPLOAD_DIR) if os.path.isfile(os.path.join(UPLOAD_DIR, f))])}

@app.post("/api/admin/upload")
async def upload(channel: str, file: UploadFile = File(...), u: dict = Depends(require_owner)):
    chs = load(CHANNELS_FILE, [])
    if not any(c["id"] == channel for c in chs): raise HTTPException(400, "Canale non valido")
    fn = datetime.datetime.now().strftime("%Y%m%d_%H%M%S") + "_" + file.filename
    filepath = os.path.join(UPLOAD_DIR, fn)
    with open(filepath, "wb") as b: b.write(await file.read())
    
    # Estrai e salva metadati
    meta = extract_metadata(filepath)
    metadata = load(METADATA_FILE, {})
    metadata[fn] = meta
    save(METADATA_FILE, metadata)
    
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

@app.get("/api/admin/loops")
def get_loops(u: dict = Depends(require_owner)): return load(ROTATION_FILE, {})

@app.post("/api/admin/set-loop")
def set_loop(channel: str, files: str, interval: int, u: dict = Depends(require_owner)):
    fl = json.loads(files)
    if not fl: raise HTTPException(400, "Lista vuota")
    if not valid_cid(channel): raise HTTPException(400, "Canale errato")
    rots = load(ROTATION_FILE, {})
    rots[channel] = {"files": fl, "index": 0, "interval": max(10, interval),
                     "last_switch": datetime.datetime.now().timestamp()}
    save(ROTATION_FILE, rots)
    return {"message": "Loop avviato con " + str(len(fl)) + " file"}

@app.delete("/api/admin/loop/{channel}")
def stop_loop(channel: str, u: dict = Depends(require_owner)):
    rots = load(ROTATION_FILE, {}); rots.pop(channel, None); save(ROTATION_FILE, rots)
    return {"message": "Loop fermato"}

@app.get("/api/current-track")
def current_track(channel: str = "arte_visiva"):
    fn = get_current_loop(channel)
    if not fn: return {"status": "silence", "channel": channel}
    fp = os.path.join(UPLOAD_DIR, fn)
    if not os.path.exists(fp): return {"status": "error", "message": "File mancante"}
    meta = load(METADATA_FILE, {}).get(fn, {"title": fn, "artist": "Sconosciuto"})
    return {"status": "playing", "channel": channel, "filename": fn,
            "url": "/uploads/" + fn, "metadata": meta}

@app.get("/now_playing/{channel}")
def now_playing(channel: str):
    fn = get_current_loop(channel)
    if not fn: return {"status": "silence"}
    fp = os.path.join(UPLOAD_DIR, fn)
    if os.path.exists(fp):
        ext = fn.split(".")[-1].lower()
        return FileResponse(fp, media_type=MIME.get(ext, "application/octet-stream"))
    return {"status": "error"}

@app.post("/api/admin/backup")
def create_backup(u: dict = Depends(require_owner)):
    """Crea backup manuale"""
    timestamp = datetime.datetime.now().strftime("%Y%m%d_%H%M%S")
    backup_name = f"backup_{timestamp}.tar.gz"
    backup_path = os.path.join(BACKUP_DIR, backup_name)
    
    try:
        with shutil.make_archive(backup_path.replace(".tar.gz", ""), "gztar", UPLOAD_DIR):
            pass
        return {"message": "Backup creato", "filename": backup_name}
    except Exception as e:
        raise HTTPException(500, f"Errore backup: {str(e)}")

@app.get("/api/admin/backups")
def list_backups(u: dict = Depends(require_owner)):
    """Lista backup disponibili"""
    backups = []
    for f in os.listdir(BACKUP_DIR):
        if f.endswith(".tar.gz"):
            fp = os.path.join(BACKUP_DIR, f)
            backups.append({
                "filename": f,
                "size": os.path.getsize(fp),
                "created": datetime.datetime.fromtimestamp(os.path.getctime(fp)).isoformat()
            })
    return {"backups": sorted(backups, key=lambda x: x["created"], reverse=True)}

@app.delete("/api/admin/backups/{filename}")
def delete_backup(filename: str, u: dict = Depends(require_owner)):
    """Elimina un backup"""
    fp = os.path.join(BACKUP_DIR, filename)
    if not os.path.exists(fp): raise HTTPException(404, "Backup non trovato")
    os.remove(fp)
    return {"message": "Backup eliminato"}

if __name__ == "__main__":
    import uvicorn
    print("\n" + "=" * 50)
    print("  RADIO DELL'ARTE PRO")
    print("  HOME  : http://127.0.0.1:8000/")
    print("  OWNER : matteo@radioarte.it / arte2026")
    print("  ICECAST: http://127.0.0.1:8001/")
    print("=" * 50 + "\n")
    uvicorn.run(app, host="127.0.0.1", port=8000)
