#!/usr/bin/env python3
"""Cliente MyShell: recibe tareas y envía resultados mediante la API HTTP de VentasHLG."""
from __future__ import annotations

import configparser
import os
import subprocess
import sys
import threading
import time
import uuid
from pathlib import Path
from urllib.error import HTTPError, URLError
from urllib.parse import urlencode
from urllib.request import Request, urlopen

BASE_DIR = Path(__file__).resolve().parent
CONFIG_FILE = BASE_DIR / "conf.ini"
ALLOWED_TASKS = {"status", "hostname", "uptime", "disk_usage"}


def load_config() -> configparser.ConfigParser:
    config = configparser.ConfigParser()
    config.optionxform = str
    if not CONFIG_FILE.exists():
        config["MYSHELL"] = {
            "IDENTIFICADOR": str(uuid.uuid4()),
            "PATH": "worker.py",
            "API_URL": "https://ventashlg.infinityfree.me/myshell/api.php",
            "API_KEY": "PEGA_AQUI_LA_CLAVE_API",
            "POLL_SECONDS": "5",
            "REQUEST_TIMEOUT": "30",
        }
        with CONFIG_FILE.open("w", encoding="utf-8") as stream:
            config.write(stream)
        print(f"Se creó {CONFIG_FILE}. Completa API_KEY antes de iniciar.", flush=True)
        return config

    config.read(CONFIG_FILE, encoding="utf-8")
    if "MYSHELL" not in config:
        raise RuntimeError("Falta la sección [MYSHELL] en conf.ini.")
    section = config["MYSHELL"]
    changed = False
    if not section.get("IDENTIFICADOR", "").strip():
        section["IDENTIFICADOR"] = str(uuid.uuid4())
        changed = True
        print("Se generó y guardó un IDENTIFICADOR nuevo.", flush=True)

    # Migra automáticamente configuraciones antiguas basadas en FTP.
    defaults = {
        "API_URL": "https://ventashlg.infinityfree.me/myshell/api.php",
        "API_KEY": "PEGA_AQUI_LA_CLAVE_API",
        "POLL_SECONDS": "5",
        "REQUEST_TIMEOUT": "30",
    }
    for key, value in defaults.items():
        if not section.get(key, "").strip():
            section[key] = value
            changed = True

    for obsolete in ("FTP_HOST", "FTP_USER", "FTP_PASSWORD", "FTP_PORT", "FTP_REMOTE_DIR"):
        if config.remove_option("MYSHELL", obsolete):
            changed = True

    if changed:
        with CONFIG_FILE.open("w", encoding="utf-8") as stream:
            config.write(stream)
        print("Se actualizó conf.ini a la configuración de la API HTTPS.", flush=True)
    return config


def api_post(section: configparser.SectionProxy, fields: dict[str, str]) -> dict[str, str]:
    url = section.get("API_URL", "").strip()
    api_key = section.get("API_KEY", "").strip()
    if not url.startswith("https://"):
        raise RuntimeError("API_URL debe ser una dirección HTTPS.")
    if not api_key or api_key.startswith("PEGA_AQUI_"):
        raise RuntimeError("Completa API_KEY en client/conf.ini.")

    payload = urlencode(fields).encode("ascii")
    request = Request(
        url,
        data=payload,
        headers={
            "Content-Type": "text/plain; charset=utf-8",
            "X-API-Key": api_key,
            "User-Agent": "MyShell-Client/1.0",
        },
        method="POST",
    )
    timeout = max(5, section.getint("REQUEST_TIMEOUT", fallback=30))
    try:
        with urlopen(request, timeout=timeout) as response:
            body = response.read(100001).decode("utf-8", "replace")
    except HTTPError as exc:
        body = exc.read(4096).decode("utf-8", "replace").strip()
        raise RuntimeError(f"API HTTP {exc.code}: {body or exc.reason}") from exc
    except (URLError, TimeoutError, OSError) as exc:
        raise RuntimeError(f"No se pudo conectar con la API: {exc}") from exc

    lines = [line.strip() for line in body.splitlines() if line.strip()]
    if not lines or lines[0] != "OK":
        detail = " | ".join(lines[:4]) if lines else "respuesta vacía"
        raise RuntimeError(f"Respuesta no válida de la API: {detail}")
    result: dict[str, str] = {}
    for line in lines[1:]:
        if "=" in line:
            key, value = line.split("=", 1)
            result[key] = value
    return result


def register_client(section: configparser.SectionProxy, client_id: str) -> None:
    result = api_post(section, {"action": "register", "id": client_id})
    if result.get("id") != client_id:
        raise RuntimeError("La API no confirmó el identificador del cliente.")


def take_command(section: configparser.SectionProxy, client_id: str) -> str:
    result = api_post(section, {"action": "pull", "id": client_id})
    task = result.get("task", "none")
    if task == "none":
        return ""
    if task not in ALLOWED_TASKS:
        raise RuntimeError(f"La API devolvió una tarea no permitida: {task}")
    return task


def send_output(section: configparser.SectionProxy, client_id: str, label: str, line: str) -> None:
    output = f"[{label}] {line}"
    api_post(section, {"action": "report", "id": client_id, "output": output})


def conectar(
    section: configparser.SectionProxy,
    client_id: str,
    worker_path: Path,
    poll_seconds: float,
) -> None:
    if not worker_path.is_file():
        raise FileNotFoundError(f"No existe el programa indicado en PATH: {worker_path}")

    process = subprocess.Popen(
        [sys.executable, str(worker_path)],
        stdin=subprocess.PIPE,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        text=True,
        encoding="utf-8",
        errors="replace",
        bufsize=1,
        shell=False,
        cwd=str(worker_path.parent),
    )

    def forward_output(stream, label: str) -> None:
        try:
            for line in iter(stream.readline, ""):
                value = line.rstrip("\r\n")
                if value:
                    try:
                        send_output(section, client_id, label, value)
                    except Exception as exc:
                        print(f"No se pudo enviar la salida a la API: {exc}", file=sys.stderr, flush=True)
        finally:
            stream.close()

    def read_tasks() -> None:
        while process.poll() is None:
            try:
                task = take_command(section, client_id)
                if task and process.stdin:
                    process.stdin.write(task + "\n")
                    process.stdin.flush()
                    print(f"Tarea recibida: {task}", flush=True)
            except Exception as exc:
                print(f"Consulta a la API fallida: {exc}", file=sys.stderr, flush=True)
            time.sleep(poll_seconds)

    threads = [
        threading.Thread(target=forward_output, args=(process.stdout, "STDOUT"), daemon=True),
        threading.Thread(target=forward_output, args=(process.stderr, "STDERR"), daemon=True),
        threading.Thread(target=read_tasks, daemon=True),
    ]
    for thread in threads:
        thread.start()
    try:
        process.wait()
    finally:
        if process.stdin:
            try:
                process.stdin.close()
            except OSError:
                pass
        for thread in threads[:2]:
            thread.join(timeout=3)


def main() -> int:
    config = load_config()
    section = config["MYSHELL"]
    client_id = section["IDENTIFICADOR"].strip()
    worker_value = section.get("PATH", "worker.py").strip()
    poll_seconds = max(5.0, section.getfloat("POLL_SECONDS", fallback=5.0))

    worker_path = Path(worker_value).expanduser()
    if not worker_path.is_absolute():
        worker_path = (BASE_DIR / worker_path).resolve()

    while True:
        try:
            register_client(section, client_id)
            print(f"MyShell conectado por HTTPS. ID: {client_id}", flush=True)
            conectar(section, client_id, worker_path, poll_seconds)
        except KeyboardInterrupt:
            print("\nCliente detenido por el usuario.", flush=True)
            return 0
        except Exception as exc:
            print(f"Conexión con MyShell interrumpida: {exc}", file=sys.stderr, flush=True)
        time.sleep(5)


if __name__ == "__main__":
    raise SystemExit(main())
