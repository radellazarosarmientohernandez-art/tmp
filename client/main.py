#!/usr/bin/env python3
"""Cliente MyShell: comunicación HTTPS y supervisión de un trabajador local limitado."""
from __future__ import annotations

import configparser
import json
import os
import subprocess
import sys
import threading
import time
import urllib.error
import urllib.request
import uuid
from pathlib import Path

BASE_DIR = Path(__file__).resolve().parent
CONFIG_FILE = BASE_DIR / "conf.ini"
DEFAULT_SERVER = "https://ventashlg.infinityfree.me/myshell/api.php"


def load_config() -> configparser.ConfigParser:
    config = configparser.ConfigParser()
    config.optionxform = str
    if not CONFIG_FILE.exists():
        config["MYSHELL"] = {
            "IDENTIFICADOR": str(uuid.uuid4()),
            "PATH": str((BASE_DIR / "worker.py").resolve()),
            "SERVER_URL": DEFAULT_SERVER,
            "API_KEY": "REEMPLAZA_CON_LA_MISMA_CLAVE_CONFIGURADA_EN_EL_SERVIDOR",
            "POLL_SECONDS": "5",
        }
        with CONFIG_FILE.open("w", encoding="utf-8") as stream:
            config.write(stream)
        print(f"Se creó {CONFIG_FILE}. Configura API_KEY antes de iniciar.", flush=True)
        return config

    config.read(CONFIG_FILE, encoding="utf-8")
    if "MYSHELL" not in config:
        raise RuntimeError("Falta la sección [MYSHELL] en conf.ini.")
    section = config["MYSHELL"]
    if not section.get("IDENTIFICADOR", "").strip():
        section["IDENTIFICADOR"] = str(uuid.uuid4())
        with CONFIG_FILE.open("w", encoding="utf-8") as stream:
            config.write(stream)
        print("Se generó y guardó un IDENTIFICADOR nuevo.", flush=True)
    return config


def post_json(url: str, api_key: str, payload: dict) -> dict:
    body = json.dumps(payload, ensure_ascii=False).encode("utf-8")
    request = urllib.request.Request(
        url,
        data=body,
        headers={
            "Content-Type": "application/json; charset=utf-8",
            "X-MyShell-Key": api_key,
            "User-Agent": "MyShell-Client/1.0",
        },
        method="POST",
    )
    with urllib.request.urlopen(request, timeout=15) as response:
        result = json.loads(response.read().decode("utf-8"))
    if not result.get("ok"):
        raise RuntimeError(result.get("error", "Respuesta no válida del servidor"))
    return result


def conectar(url: str, api_key: str, client_id: str, worker_path: Path, poll_seconds: float) -> None:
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
                        post_json(url, api_key, {
                            "action": "output",
                            "id_cliente": client_id,
                            "output": f"[{label}] {value}",
                        })
                    except Exception as exc:
                        print(f"No se pudo enviar la salida: {exc}", file=sys.stderr, flush=True)
        finally:
            stream.close()

    def read_tasks() -> None:
        while process.poll() is None:
            try:
                result = post_json(url, api_key, {
                    "action": "poll",
                    "id_cliente": client_id,
                })
                task = str(result.get("cmd", "")).strip()
                if task and process.stdin:
                    process.stdin.write(task + "\n")
                    process.stdin.flush()
            except (urllib.error.URLError, TimeoutError, RuntimeError, OSError) as exc:
                print(f"Consulta de tareas fallida: {exc}", file=sys.stderr, flush=True)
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
            thread.join(timeout=2)


def main() -> int:
    config = load_config()
    section = config["MYSHELL"]
    client_id = section["IDENTIFICADOR"].strip()
    url = section.get("SERVER_URL", DEFAULT_SERVER).strip()
    api_key = section.get("API_KEY", "").strip()
    worker_value = section.get("PATH", "worker.py").strip()
    poll_seconds = max(5.0, section.getfloat("POLL_SECONDS", fallback=5.0))

    if not api_key or api_key.startswith("REEMPLAZA_"):
        print("Configura API_KEY en conf.ini antes de iniciar.", file=sys.stderr)
        return 2
    if not url.startswith("https://"):
        print("SERVER_URL debe utilizar HTTPS.", file=sys.stderr)
        return 2

    worker_path = Path(worker_value).expanduser()
    if not worker_path.is_absolute():
        worker_path = (BASE_DIR / worker_path).resolve()

    while True:
        try:
            post_json(url, api_key, {"action": "register", "id_cliente": client_id})
            print(f"MyShell conectado. ID: {client_id}", flush=True)
            conectar(url, api_key, client_id, worker_path, poll_seconds)
        except KeyboardInterrupt:
            print("\nCliente detenido por el usuario.", flush=True)
            return 0
        except Exception as exc:
            print(f"Conexión interrumpida: {exc}", file=sys.stderr, flush=True)
        time.sleep(5)


if __name__ == "__main__":
    raise SystemExit(main())
