#!/usr/bin/env python3
"""Acceso a Google Drive para el cliente MyShell."""
from __future__ import annotations

import io
import json
import threading
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from google.auth.transport.requests import Request
from google.oauth2.credentials import Credentials
from google_auth_oauthlib.flow import InstalledAppFlow
from googleapiclient.discovery import build
from googleapiclient.errors import HttpError
from googleapiclient.http import MediaIoBaseDownload, MediaIoBaseUpload

SCOPES = ["https://www.googleapis.com/auth/drive.file"]
FOLDER_MIME = "application/vnd.google-apps.folder"


def utc_now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def _escape_query(value: str) -> str:
    return value.replace("\\", "\\\\").replace("'", "\\'")


class MyShellDrive:
    """Mantiene la estructura MyShell y las operaciones de archivos de un cliente."""

    def __init__(self, base_dir: Path, credentials_name: str = "credentials.json",
                 token_name: str = "token.json") -> None:
        self.base_dir = base_dir
        self.credentials_path = base_dir / credentials_name
        self.token_path = base_dir / token_name
        self._credentials = self._authenticate()
        # httplib2, usado internamente por googleapiclient, no es thread-safe.
        # Cada hilo obtiene su propio servicio, transporte HTTP y copia de credenciales.
        self._thread_services = threading.local()
        self.root_id = self._ensure_folder("MyShell")
        self.clients_id = self._ensure_folder("clientes", self.root_id)
        self.server_id = self._ensure_folder("servidor", self.root_id)

    @property
    def service(self):
        service = getattr(self._thread_services, "service", None)
        if service is None:
            credentials = Credentials.from_authorized_user_info(
                json.loads(self._credentials.to_json()), SCOPES
            )
            service = build(
                "drive", "v3", credentials=credentials, cache_discovery=False
            )
            self._thread_services.service = service
        return service

    def _authenticate(self):
        if not self.credentials_path.is_file():
            raise FileNotFoundError(
                f"No se encontró {self.credentials_path}. "
                "Coloca el JSON OAuth de la aplicación Desktop en client/credentials.json."
            )

        credentials = None
        if self.token_path.is_file():
            try:
                credentials = Credentials.from_authorized_user_file(
                    str(self.token_path), SCOPES
                )
            except (ValueError, OSError):
                credentials = None

        if credentials and credentials.expired and credentials.refresh_token:
            try:
                credentials.refresh(Request())
            except Exception:
                # Si el refresh token fue revocado o caducó, solicitar autorización otra vez.
                credentials = None

        if not credentials or not credentials.valid:
            flow = InstalledAppFlow.from_client_secrets_file(
                str(self.credentials_path), SCOPES
            )
            credentials = flow.run_local_server(
                host="localhost", port=0, open_browser=True,
                authorization_prompt_message="Abre esta dirección para autorizar MyShell: {url}",
                success_message="Autorización completada. Puedes cerrar esta ventana.",
            )

        self.token_path.write_text(credentials.to_json(), encoding="utf-8")
        try:
            self.token_path.chmod(0o600)
        except OSError:
            pass

        return credentials

    def _list(self, query: str, fields: str = "files(id,name,mimeType,modifiedTime),nextPageToken") -> list[dict[str, Any]]:
        items: list[dict[str, Any]] = []
        page_token = None
        while True:
            response = self.service.files().list(
                q=f"({query}) and trashed = false",
                spaces="drive",
                pageSize=1000,
                pageToken=page_token,
                fields=fields,
            ).execute()
            items.extend(response.get("files", []))
            page_token = response.get("nextPageToken")
            if not page_token:
                return items

    def _find(self, name: str, parent_id: str | None = None,
              mime_type: str | None = None) -> dict[str, Any] | None:
        parts = [f"name = '{_escape_query(name)}'"]
        if parent_id:
            parts.append(f"'{_escape_query(parent_id)}' in parents")
        if mime_type:
            parts.append(f"mimeType = '{mime_type}'")
        found = self._list(" and ".join(parts))
        return found[0] if found else None

    def _ensure_folder(self, name: str, parent_id: str | None = None) -> str:
        folder = self._find(name, parent_id, FOLDER_MIME)
        if folder:
            return str(folder["id"])
        metadata: dict[str, Any] = {"name": name, "mimeType": FOLDER_MIME}
        if parent_id:
            metadata["parents"] = [parent_id]
        created = self.service.files().create(
            body=metadata, fields="id,name"
        ).execute()
        return str(created["id"])

    def _ensure_file(self, name: str, parent_id: str, initial: str = "") -> str:
        existing = self._find(name, parent_id)
        if existing:
            return str(existing["id"])
        metadata = {"name": name, "mimeType": "text/plain", "parents": [parent_id]}
        media = MediaIoBaseUpload(
            io.BytesIO(initial.encode("utf-8")),
            mimetype="text/plain; charset=utf-8",
            resumable=False,
        )
        created = self.service.files().create(
            body=metadata, media_body=media, fields="id,name"
        ).execute()
        return str(created["id"])

    def _download(self, file_id: str) -> str:
        request = self.service.files().get_media(fileId=file_id)
        output = io.BytesIO()
        downloader = MediaIoBaseDownload(output, request)
        done = False
        while not done:
            _, done = downloader.next_chunk()
        return output.getvalue().decode("utf-8", errors="replace")

    def _upload(self, file_id: str, content: str) -> None:
        """Reemplaza el contenido usando una sesión de carga reanudable."""
        payload = content.encode("utf-8")

        for attempt in range(2):
            media = MediaIoBaseUpload(
                io.BytesIO(payload),
                mimetype="text/plain; charset=utf-8",
                chunksize=256 * 1024,
                resumable=True,
            )
            request = self.service.files().update(
                fileId=file_id,
                media_body=media,
                fields="id,size,modifiedTime",
            )

            try:
                response = None
                while response is None:
                    _, response = request.next_chunk()
                return
            except HttpError as exc:
                if exc.resp.status == 416 and attempt == 0:
                    continue
                raise

        raise RuntimeError("Google Drive no pudo completar la carga del archivo.")

    def register_client(self, client_id: str) -> dict[str, str]:
        folder_id = self._ensure_folder(client_id, self.clients_id)
        files = {
            "cmd": self._ensure_file("cmd.txt", folder_id),
            "output": self._ensure_file("output.txt", folder_id),
            "name": self._ensure_file("name.txt", folder_id),
            "status": self._ensure_file("status.txt", folder_id),
        }

        self._update_registry(client_id, folder_id)
        self.update_status(files, "Activo")
        return files

    def _update_registry(self, client_id: str, folder_id: str) -> None:
        registry_id = self._ensure_file("clients.json", self.server_id, '{"clients": []}')
        try:
            data = json.loads(self._download(registry_id))
        except (ValueError, TypeError):
            data = {"clients": []}
        if isinstance(data, list):
            records = data
            data = {"clients": records}
        if not isinstance(data, dict):
            data = {"clients": []}
        records = data.get("clients")
        if not isinstance(records, list):
            records = []
            data["clients"] = records

        record = next(
            (item for item in records
             if isinstance(item, dict)
             and str(item.get("uuid", item.get("id", ""))).lower() == client_id.lower()),
            None,
        )
        if record is None:
            record = {"uuid": client_id, "folder_id": folder_id, "created_at": utc_now()}
            records.append(record)
        record.update({
            "uuid": client_id,
            "id": client_id,
            "folder_id": folder_id,
            "last_seen": utc_now(),
        })
        self._upload(registry_id, json.dumps(data, ensure_ascii=False, indent=2))

    def update_status(self, files: dict[str, str], state: str = "Activo") -> None:
        self._upload(files["status"], f"{state} | {utc_now()}")

    def read_command(self, files: dict[str, str]) -> str:
        command = self._download(files["cmd"])
        if command.strip():
            self._upload(files["cmd"], "")
        return command.strip()

    def write_output(self, files: dict[str, str], complete_output: str) -> None:
        self._upload(files["output"], complete_output)

    def close(self, files: dict[str, str], state: str = "Detenido") -> None:
        self.update_status(files, state)
