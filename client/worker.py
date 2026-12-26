#!/usr/bin/env python3
"""Trabajador local: solo acepta operaciones de diagnóstico predefinidas."""
from __future__ import annotations

import datetime
import os
import platform
import shutil
import socket
import sys
import time


def run_task(task: str) -> str:
    if task == "status":
        return f"Estado: activo | Python: {platform.python_version()} | Sistema: {platform.platform()}"
    if task == "hostname":
        return f"Nombre del equipo: {socket.gethostname()}"
    if task == "uptime":
        try:
            with open("/proc/uptime", "r", encoding="ascii") as stream:
                seconds = float(stream.read().split()[0])
            return f"Tiempo encendido: {str(datetime.timedelta(seconds=int(seconds)))}"
        except (OSError, ValueError, IndexError):
            return "No se pudo obtener el tiempo de actividad en este sistema."
    if task == "disk_usage":
        usage = shutil.disk_usage(os.path.abspath(os.sep))
        total = usage.total / (1024 ** 3)
        used = usage.used / (1024 ** 3)
        free = usage.free / (1024 ** 3)
        return f"Disco raíz: total {total:.2f} GiB | usado {used:.2f} GiB | libre {free:.2f} GiB"
    raise ValueError("Tarea no autorizada")


def main() -> int:
    print("Trabajador MyShell iniciado. Esperando tareas autorizadas...", flush=True)
    for line in sys.stdin:
        task = line.strip()
        if not task:
            continue
        try:
            print(f"{datetime.datetime.now().astimezone().isoformat(timespec='seconds')} | {run_task(task)}", flush=True)
        except ValueError:
            print("Tarea rechazada: operación no autorizada.", file=sys.stderr, flush=True)
        except Exception as exc:
            print(f"Error al procesar tarea: {type(exc).__name__}", file=sys.stderr, flush=True)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
