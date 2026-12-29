#!/usr/bin/env python3
"""Cliente MyShell: recibe comandos y sincroniza su salida mediante Google Drive."""
from __future__ import annotations

import configparser
import subprocess
import sys
import threading
import time
import uuid
from pathlib import Path

from google_drive import MyShellDrive

BASE_DIR = Path(__file__).resolve().parent
CONFIG_FILE = BASE_DIR / "conf.ini"
ALLOWED_TASKS = {"status", "hostname", "uptime", "disk_usage"}


def load_config() -> configparser.ConfigParser:
    config = configparser.ConfigParser()
    config.optionxform = str

    if CONFIG_FILE.exists():
        config.read(CONFIG_FILE, encoding="utf-8")
        if "MYSHELL" not in config:
            raise RuntimeError("Falta la sección [MYSHELL] en conf.ini.")
    else:
        config["MYSHELL"] = {}

    section = config["MYSHELL"]
    changed = False

    if not section.get("IDENTIFICADOR", "").strip():
        section["IDENTIFICADOR"] = str(uuid.uuid4())
        changed = True
        print("Se generó y guardó el UUID persistente del cliente.", flush=True)

    defaults = {
        "PATH": "worker.py",
        "GOOGLE_CREDENTIALS": "credentials.json",
        "GOOGLE_TOKEN": "token.json",
        "POLL_SECONDS": "5",
        "OUTPUT_SYNC_SECONDS": "3",
    }
    for key, value in defaults.items():
        if not section.get(key, "").strip():
            section[key] = value
            changed = True

    # Retira los parámetros del transporte HTTPS anterior.
    for obsolete in ("API_URL", "API_KEY", "REQUEST_TIMEOUT"):
        if config.remove_option("MYSHELL", obsolete):
            changed = True

    if changed:
        with CONFIG_FILE.open("w", encoding="utf-8") as stream:
            config.write(stream)
        print("Se guardó la configuración de Google Drive en conf.ini.", flush=True)

    return config


def resolve_path(value: str) -> Path:
    path = Path(value).expanduser()
    return path if path.is_absolute() else (BASE_DIR / path).resolve()


def start_worker(worker_path: Path) -> subprocess.Popen:
    if not worker_path.is_file():
        raise FileNotFoundError(f"No existe el programa indicado en PATH: {worker_path}")

    return subprocess.Popen(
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


def run_connected_client(
    drive: MyShellDrive,
    files: dict[str, str],
    worker_path: Path,
    poll_seconds: float,
    sync_seconds: float,
) -> None:
    process = start_worker(worker_path)
    # Cada nueva ejecución comienza con un registro de salida vacío.
    drive.write_output(files, "")
    output_parts: list[str] = []
    stop_event = threading.Event()

    def collect_output(stream) -> None:
        try:
            for chunk in iter(stream.readline, ""):
                if chunk:
                    # stdout y stderr se incorporan al mismo acumulador, sin etiquetas.
                    output_parts.append(chunk)
        finally:
            stream.close()

    def poll_commands() -> None:
        while not stop_event.is_set() and process.poll() is None:
            try:
                command = drive.read_command(files)
                if command:
                    if process.stdin and not process.stdin.closed:
                        process.stdin.write(command + "\n")
                        process.stdin.flush()
                        print("Se recibió un comando desde cmd.txt.", flush=True)
                    else:
                        print("El proceso hijo ya no acepta comandos.", file=sys.stderr, flush=True)
            except Exception as exc:
                print(f"No se pudo consultar cmd.txt: {exc}", file=sys.stderr, flush=True)
            stop_event.wait(poll_seconds)

    stdout_thread = threading.Thread(
        target=collect_output, args=(process.stdout,), name="myshell-stdout", daemon=True
    )
    stderr_thread = threading.Thread(
        target=collect_output, args=(process.stderr,), name="myshell-stderr", daemon=True
    )
    command_thread = threading.Thread(
        target=poll_commands, name="myshell-command-poll", daemon=True
    )

    for thread in (stdout_thread, stderr_thread, command_thread):
        thread.start()

    sync_interval = max(1.0, sync_seconds)
    next_status = time.monotonic()
    last_output = ""

    try:
        while process.poll() is None:
            time.sleep(sync_interval)
            complete_output = "".join(output_parts)
            if complete_output != last_output:
                drive.write_output(files, complete_output)
                last_output = complete_output

            if time.monotonic() >= next_status:
                drive.update_status(files, "Activo")
                next_status = time.monotonic() + 30

        stdout_thread.join(timeout=3)
        stderr_thread.join(timeout=3)

        complete_output = "".join(output_parts)
        if complete_output != last_output:
            drive.write_output(files, complete_output)
        drive.update_status(files, f"Proceso finalizado (código {process.returncode})")

    except KeyboardInterrupt:
        print("\nDeteniendo MyShell...", flush=True)
        stop_event.set()
        if process.poll() is None:
            process.terminate()
            try:
                process.wait(timeout=5)
            except subprocess.TimeoutExpired:
                process.kill()
                process.wait()
        stdout_thread.join(timeout=3)
        stderr_thread.join(timeout=3)
        drive.write_output(files, "".join(output_parts))
        drive.update_status(files, "Detenido por el usuario")
        raise
    finally:
        stop_event.set()
        if process.stdin and not process.stdin.closed:
            try:
                process.stdin.close()
            except OSError:
                pass


def main() -> int:
    config = load_config()
    section = config["MYSHELL"]

    client_id = section.get("IDENTIFICADOR", "").strip()
    worker_path = resolve_path(section.get("PATH", "worker.py"))
    credentials_name = section.get("GOOGLE_CREDENTIALS", "credentials.json").strip()
    token_name = section.get("GOOGLE_TOKEN", "token.json").strip()
    poll_seconds = max(2.0, section.getfloat("POLL_SECONDS", fallback=5.0))
    sync_seconds = max(1.0, section.getfloat("OUTPUT_SYNC_SECONDS", fallback=3.0))

    while True:
        drive = None
        files = None
        try:
            drive = MyShellDrive(BASE_DIR, credentials_name, token_name)
            files = drive.register_client(client_id)
            print("MyShell conectado con Google Drive.", flush=True)
            print(f"UUID del cliente: {client_id}", flush=True)
            print(f"Carpeta del cliente creada/verificada en MyShell/clientes/{client_id}", flush=True)

            run_connected_client(
                drive, files, worker_path, poll_seconds, sync_seconds
            )
            print("El proceso hijo terminó. Se iniciará uno nuevo en 5 segundos.", flush=True)
            time.sleep(5)

        except KeyboardInterrupt:
            if drive and files:
                try:
                    drive.close(files, "Detenido por el usuario")
                except Exception as exc:
                    print(f"No se pudo actualizar status.txt: {exc}", file=sys.stderr)
            print("Cliente MyShell detenido.", flush=True)
            return 0

        except Exception as exc:
            print(f"Conexión con Google Drive interrumpida: {exc}", file=sys.stderr, flush=True)
            if drive and files:
                try:
                    drive.close(files, "Desconectado")
                except Exception:
                    pass
            print("Se intentará reconectar en 10 segundos.", flush=True)
            time.sleep(10)


if __name__ == "__main__":
    raise SystemExit(main())
