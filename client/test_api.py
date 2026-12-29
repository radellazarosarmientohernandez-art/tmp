#!/usr/bin/env python3
"""Prueba de diagnóstico de acceso a la API MyShell de VentasHLG.

No intenta resolver ni eludir desafíos anti-bots. Comprueba si una petición
HTTPS normal desde Python llega a api.php y muestra un diagnóstico seguro.
"""
from __future__ import annotations

import configparser
import sys
from pathlib import Path
from urllib.error import HTTPError, URLError
from urllib.parse import urlencode
from urllib.request import Request, urlopen

BASE_DIR = Path(__file__).resolve().parent
CONFIG_FILE = BASE_DIR / "conf.ini"


def main() -> int:
    if not CONFIG_FILE.is_file():
        print("No existe client/conf.ini. Ejecuta primero main.py para crearlo.")
        return 1

    config = configparser.ConfigParser()
    config.optionxform = str
    config.read(CONFIG_FILE, encoding="utf-8")

    if "MYSHELL" not in config:
        print("Falta la sección [MYSHELL] en conf.ini.")
        return 1

    section = config["MYSHELL"]
    url = section.get("API_URL", "").strip()
    api_key = section.get("API_KEY", "").strip()
    client_id = section.get("IDENTIFICADOR", "").strip()

    if not url.startswith("https://"):
        print("API_URL debe comenzar por https://")
        return 1
    if not api_key or api_key.startswith("PEGA_AQUI_"):
        print("Completa API_KEY en client/conf.ini. No la compartas.")
        return 1
    if not client_id:
        print("IDENTIFICADOR está vacío. Ejecuta main.py una vez para generarlo.")
        return 1

    # register es idempotente: utiliza el identificador ya guardado por el cliente.
    payload = urlencode({"action": "register", "id": client_id}).encode("ascii")
    request = Request(
        url,
        data=payload,
        headers={
            "Content-Type": "text/plain; charset=utf-8",
            "X-API-Key": api_key,
            "User-Agent": "MyShell-Diagnostic/1.0",
        },
        method="POST",
    )

    timeout = max(5, section.getint("REQUEST_TIMEOUT", fallback=30))
    print(f"Probando POST HTTPS a: {url}")
    print("Acción: register (con el identificador local existente)")
    print("La clave API se mantiene oculta.")

    try:
        response = urlopen(request, timeout=timeout)
    except HTTPError as exc:
        response = exc
        print(f"Estado HTTP: {exc.code}")
    except (URLError, TimeoutError, OSError) as exc:
        print(f"Error de conexión: {exc}")
        return 2

    try:
        status = getattr(response, "status", getattr(response, "code", "desconocido"))
        headers = response.headers
        body = response.read(12000).decode("utf-8", "replace")
    finally:
        response.close()

    print(f"Estado HTTP: {status}")
    print(f"Content-Type: {headers.get('Content-Type', '(no indicado)')}")
    print(f"Server: {headers.get('Server', '(no indicado)')}")
    print(f"Set-Cookie presente: {'sí' if headers.get('Set-Cookie') else 'no'}")

    normalized = body.lower()
    if "__test" in normalized and ("/aes.js" in normalized or "slow aes" in normalized):
        print("\nRESULTADO: se recibió el desafío JavaScript anti-bots de InfinityFree.")
        print("La petición automatizada no llegó a recibir la respuesta de la API.")
        print("Este diagnóstico no ejecuta ni intenta resolver ese desafío.")
        return 3

    if body.lstrip().startswith("<"):
        print("\nRESULTADO: el servidor devolvió HTML en lugar de la respuesta de la API.")
        print("Primeros 1200 caracteres de la respuesta:")
        print(body[:1200])
        return 4

    print("\nRespuesta de la API (clave omitida):")
    print(body[:4000])
    if body.splitlines()[:1] == ["OK"]:
        print("\nRESULTADO: la petición llegó a un endpoint que respondió OK.")
        return 0

    print("\nRESULTADO: respuesta recibida, pero no tiene el formato OK esperado.")
    return 5


if __name__ == "__main__":
    raise SystemExit(main())
