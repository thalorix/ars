#!/bin/bash
# Backup automatico Radio dell'Arte
# Aggiungere a crontab: 0 3 * * * /home/matteo/Musica/radio_arte/auto_backup.sh

RADIO_DIR="/home/matteo/Musica/radio_arte"
BACKUP_DIR="$RADIO_DIR/backups"
TIMESTAMP=$(date +%Y%m%d_%H%M%S)
BACKUP_FILE="$BACKUP_DIR/auto_backup_$TIMESTAMP.tar.gz"

echo "[$(date)] Inizio backup..."
cd "$RADIO_DIR"
tar -czf "$BACKUP_FILE" uploads/ users.json sessions.json schedule.json channels.json rotations.json metadata.json 2>/dev/null

# Mantieni solo gli ultimi 7 backup
ls -t "$BACKUP_DIR"/auto_backup_*.tar.gz 2>/dev/null | tail -n +8 | xargs rm -f 2>/dev/null

echo "[$(date)] Backup completato: $BACKUP_FILE"
