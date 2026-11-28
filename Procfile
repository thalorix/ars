web: gunicorn -w 4 -k uvicorn.workers.UvicornWorker scheduler:app --bind 0.0.0.0:$PORT
