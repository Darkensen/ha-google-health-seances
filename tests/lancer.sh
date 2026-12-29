#!/bin/sh
# Lance les tests avec l'image de Home Assistant de ce serveur et le paquet de
# tests officiel de la même version. Le conteneur s'efface tout seul après 1 h.
set -e
cd "$(dirname "$0")/.."
N=health-seances-tests
if ! docker inspect "$N" >/dev/null 2>&1; then
  docker run -d --rm --name "$N" -v "$PWD":/src:ro --entrypoint sleep homeassistant/home-assistant 3600 >/dev/null
  docker exec "$N" sh -ec '
    V=$(python3 -c "from homeassistant.const import __version__; print(__version__)")
    pip install -q --root-user-action=ignore "pytest-homeassistant==$V" ruff'
fi
exec docker exec "$N" sh -c '
  rm -rf /work; cp -r /src /work; cd /work
  python3 -c "from homeassistant.const import __version__; print(\"Home Assistant\", __version__)"
  python3 -m pytest -q --tb=short; R=$?
  ruff check . && ruff format --check . && exit $R'
