#!/bin/bash
echo "🚀 Avvio Radio dell'Arte con uvicorn..."
exec uvicorn app:app --host 0.0.0.0 --port $PORT --log-level info
