#!/usr/bin/env python3
"""Cliente MyShell: recibe tareas y envía resultados mediante FTPS y archivos de texto."""
from __future__ import annotations

import configparser
import io
import os
import subprocess
import sys
import threading
import time
import uuid
from ftplib import FTP_TLS, error_perm
from pathlib import Path

BASE_DIR = Path(__file__).resolve().parent
CONFIG_FILE = BASE_DIR / "conf.ini"


def load_config() -> configparser.ConfigParser:
    config = configparser.ConfigParser()
    config.optionxform = str
    if not CONFIG_FILE.exists():
        config["MYSHELL"] = {
            "IDENTIFICADOR": str(uuid.uuid4()),
            "PATH": str((BASE_DIR / "worker.py").resolve()),
            "FTP_HOST": "TU_SERVIDOR_FTP",
            "FTP_USER": "TU_USUARIO_FTP",
            "FTP_PASSWORD": "ESCRIBE_AQUI_TU_CLAVE",
            "FTP_PORT": "21",
            "FTP_REMOTE_DIR": "myshell/clientes",
            "FTP_TLS": "true",
            "POLL_SECONDS": "5",
        }
        with CONFIG_FILE.open("w", encoding="utf-8") as stream:
            config.write(stream)
        print(f"Se creó {CONFIG_FILE}. Completa los datos FTP antes de iniciar.", flush=True)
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


def ftp_connect(section: configparser.SectionProxy) -> FTP_TLS:
    host = section.get("FTP_HOST", "").strip()
    user = section.get("FTP_USER", "").strip()
    password = section.get("FTP_PASSWORD", "")
    if not host or not user or not password or host.startswith("TU_") or password.startswith("ESCRIBE_"):
        raise RuntimeError("Completa FTP_HOST, FTP_USER y FTP_PASSWORD en conf.ini.")
    ftp = FTP_TLS()
    ftp.connect(host, section.getint("FTP_PORT", fallback=21), timeout=25)
    ftp.login(user, password)
    if section.getboolean("FTP_TLS", fallback=True):
        ftp.prot_p()
    else:
        # Se permite desactivar TLS solo si el servidor FTP no lo admite.
        pass
    return ftp


def remote_root(section: configparser.SectionProxy, client_id: str) -> str:
    base = section.get("FTP_REMOTE_DIR", "myshell/clientes").strip().strip("/")
    if not base:
        raise RuntimeError("FTP_REMOTE_DIR no puede estar vacío.")
    return f"/{base}/{client_id}"


def ensure_remote_directory(ftp: FTP_TLS, path: str) -> None:
    current = ""
    for part in [p for p in path.split("/") if p]:
        current += "/" + part
        try:
            ftp.mkd(current)
        except error_perm as exc:
            # 550 también significa que el directorio ya existe; se confirma con cwd.
            try:
                ftp.cwd(current)
            except error_perm:
                raise RuntimeError(f"No se puede crear o abrir el directorio FTP {current}: {exc}") from exc
        else:
            ftp.cwd(current)
    ftp.cwd("/")


def ensure_client_files(section: configparser.SectionProxy, client_id: str) -> None:
    root = remote_root(section, client_id)
    ftp = ftp_connect(section)
    try:
        ensure_remote_directory(ftp, root)
        ftp.cwd(root)
        for filename in ("cmd.txt", "output.txt"):
            try:
                ftp.size(filename)
            except error_perm:
                ftp.storbinary(f"STOR {filename}", io.BytesIO(b""))
        try:
            ftp.size(".htaccess")
        except error_perm:
            content = b"Require all denied\n"
            ftp.storbinary("STOR .htaccess", io.BytesIO(content))
    finally:
        try:
            ftp.quit()
        except Exception:
            ftp.close()


def take_command(section: configparser.SectionProxy, client_id: str) -> str:
    root = remote_root(section, client_id)
    claimed = f".cmd.processing.{uuid.uuid4().hex}.txt"
    ftp = ftp_connect(section)
    try:
        ftp.cwd(root)
        try:
            ftp.rename("cmd.txt", claimed)
        except error_perm:
            return ""
        chunks: list[bytes] = []
        ftp.retrbinary(f"RETR {claimed}", chunks.append)
        try:
            ftp.delete(claimed)
        except error_perm:
            pass
        return b"".join(chunks).decode("utf-8", "replace").strip()
    finally:
        try:
            ftp.quit()
        except Exception:
            ftp.close()


def append_output(section: configparser.SectionProxy, client_id: str, label: str, line: str) -> None:
    root = remote_root(section, client_id)
    payload = f"[{label}] {line}\n".encode("utf-8", "replace")
    ftp = ftp_connect(section)
    try:
        ftp.cwd(root)
        ftp.storbinary("APPE output.txt", io.BytesIO(payload))
    finally:
        try:
            ftp.quit()
        except Exception:
            ftp.close()


def conectar(section: configparser.SectionProxy, client_id: str, worker_path: Path, poll_seconds: float) -> None:
    if not worker_path.is_file():
        raise FileNotFoundError(f"No existe el programa indicado en PATH: {worker_path}")

    ensure_client_files(section, client_id)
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
                        append_output(section, client_id, label, value)
                    except Exception as exc:
                        print(f"No se pudo guardar la salida en FTP: {exc}", file=sys.stderr, flush=True)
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
                print(f"Consulta FTP fallida: {exc}", file=sys.stderr, flush=True)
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
            ensure_client_files(section, client_id)
            print(f"MyShell conectado por FTP. ID: {client_id}", flush=True)
            conectar(section, client_id, worker_path, poll_seconds)
        except KeyboardInterrupt:
            print("\nCliente detenido por el usuario.", flush=True)
            return 0
        except Exception as exc:
            print(f"Conexión FTP interrumpida: {exc}", file=sys.stderr, flush=True)
        time.sleep(5)


if __name__ == "__main__":
    raise SystemExit(main())
