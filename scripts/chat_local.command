#!/bin/zsh
# Acceso directo para macOS con la base local ya preparada.
set -e
cd "${0:A:h:h}"
url=http://127.0.0.1:8001

chat_disponible() {
  curl --silent --fail --max-time 2 "$url/" | grep -q '<title>Fitosanitarios'
}

if chat_disponible; then
  open "$url"
  exit 0
fi

if ! docker info >/dev/null 2>&1; then
  docker desktop start
fi
docker compose start --wait db

echo "El chat se va a abrir en $url. Dejá esta ventana abierta. Para detenerlo, usá Ctrl+C."
(
  for intento in {1..60}; do
    if chat_disponible; then
      open "$url"
      break
    fi
    sleep 1
  done
) &
exec .venv/bin/python -m uvicorn fitosanitarios.canales.web:app --app-dir src --host 127.0.0.1 --port 8001
