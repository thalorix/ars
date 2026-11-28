# 📻 Radio dell'Arte

Piattaforma web per streaming audio tematico (arte, letteratura, cultura).

## Caratteristiche
- ✅ Gestione canali dinamica
- ✅ Upload file audio (MP3, WAV, FLAC, OGG, AAC, ecc.)
- ✅ Playlist loop con rotazione automatica
- ✅ Programmazione cron-style
- ✅ Multi-utente con ruoli (Owner/User)
- ✅ PWA (installabile su mobile)
- ✅ Metadati ID3 automatici
- ✅ Backup automatico

## Stack Tecnologico
- **Backend**: FastAPI (Python)
- **Frontend**: HTML5 + JavaScript vanilla
- **Database**: File JSON (SQLite-ready)
- **Streaming**: File-based (Icecast2-ready per VPS)

## Deploy su Render
1. Fork questo repository
2. Crea un nuovo Web Service su Render
3. Collega il repository
4. Render rileverà automaticamente `render.yaml`
5. Aggiungi un disco persistente da 1GB per i file audio

## Sviluppo Locale
\`\`\`bash
python3 -m venv venv
source venv/bin/activate
pip install -r requirements.txt
python3 scheduler.py
\`\`\`

Apri http://127.0.0.1:8000/

## Credenziali Admin
- Email: matteo@radioarte.it
- Password: arte2026

## License
MIT
