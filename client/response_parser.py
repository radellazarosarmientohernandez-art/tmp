#!/usr/bin/env python3
"""Analiza respuestas HTTP recibidas por el cliente MyShell.

Este módulo no realiza conexiones, no ejecuta JavaScript y no intenta
superar protecciones anti-bots. Solo clasifica y describe respuestas.
"""
from __future__ import annotations

import json
from html.parser import HTMLParser
from typing import Any, Mapping


class _TitleParser(HTMLParser):
    def __init__(self) -> None:
        super().__init__()
        self._inside_title = False
        self._parts: list[str] = []

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        if tag.lower() == "title":
            self._inside_title = True

    def handle_endtag(self, tag: str) -> None:
        if tag.lower() == "title":
            self._inside_title = False

    def handle_data(self, data: str) -> None:
        if self._inside_title:
            self._parts.append(data)

    @property
    def title(self) -> str:
        return " ".join(" ".join(self._parts).split())


def _header(headers: Any, name: str) -> str:
    """Lee una cabecera tanto de HTTPMessage como de un mapping normal."""
    if headers is None:
        return ""
    try:
        value = headers.get(name, "")
        return str(value) if value is not None else ""
    except (AttributeError, TypeError):
        return ""


def detect_content_type(headers: Any, body: bytes) -> str:
    content_type = _header(headers, "Content-Type").lower()

    if "json" in content_type:
        return "JSON"
    if "html" in content_type or "xhtml" in content_type:
        return "HTML"
    if "xml" in content_type:
        return "XML"
    if "text/plain" in content_type:
        return "TEXTO"

    sample = body[:2048].lstrip().lower()
    if sample.startswith((b"<!doctype html", b"<html", b"<head", b"<body")):
        return "HTML"

    if sample.startswith((b"{", b"[")):
        try:
            json.loads(body.decode("utf-8-sig"))
            return "JSON"
        except (ValueError, UnicodeDecodeError):
            pass

    if sample.startswith(b"<?xml"):
        return "XML"

    # El protocolo actual de MyShell es texto plano aunque el servidor
    # pudiera omitir o etiquetar incorrectamente Content-Type.
    first_line = sample.splitlines()[0] if sample else b""
    if first_line in (b"ok", b"error"):
        return "TEXTO"

    return "DESCONOCIDO"


def detect_antibot(body: bytes, content_type: str) -> tuple[bool, list[str]]:
    """Busca indicadores comunes de desafíos; el resultado es heurístico."""
    if content_type != "HTML":
        return False, []

    text = body.decode("utf-8", errors="replace").lower()
    indicators = (
        "javascript required",
        "checking your browser",
        "checking if the site connection is secure",
        "verify you are human",
        "enable javascript and cookies",
        "attention required",
        "challenge-platform",
        "cf-chl-",
        "captcha",
        "anti-bot",
        "antibot",
        "/aes.js",
        "slow aes",
    )
    found = [item for item in indicators if item in text]
    return bool(found), found


def _html_title(body: bytes) -> str:
    parser = _TitleParser()
    try:
        parser.feed(body.decode("utf-8", errors="replace"))
        return parser.title
    except Exception:
        return ""


def _error_message(body: bytes, content_type: str) -> str:
    text = body.decode("utf-8", errors="replace").strip()

    if content_type == "JSON":
        try:
            value = json.loads(text)
            if isinstance(value, dict):
                for key in ("error", "message", "detail"):
                    if value.get(key):
                        return str(value[key])[:500]
        except (ValueError, TypeError):
            pass

    if content_type == "HTML":
        return _html_title(body) or "El servidor devolvió una página HTML."

    if text:
        # Evita mostrar grandes respuestas o posibles datos sensibles.
        return text[:500]
    return "El servidor no incluyó detalles."


def parse_response(status: int, headers: Any, body: bytes | str) -> dict[str, Any]:
    """Devuelve un diagnóstico estructurado sin conservar el cuerpo completo."""
    if isinstance(body, str):
        raw = body.encode("utf-8", errors="replace")
    elif isinstance(body, bytes):
        raw = body
    else:
        raise TypeError("body debe ser bytes o str")

    content_type = detect_content_type(headers, raw)
    is_antibot, indicators = detect_antibot(raw, content_type)

    result: dict[str, Any] = {
        "status": int(status),
        "content_type": content_type,
        "size": len(raw),
        "classification": "DESCONOCIDA",
        "message": "",
        "data": None,
        "antibot_indicators": indicators,
    }

    if is_antibot:
        result["classification"] = "ANTIBOT"
        result["message"] = (
            "Se detectó una página de protección anti-bots en lugar "
            "de una respuesta de la API."
        )
        return result

    if not 200 <= int(status) < 300:
        result["classification"] = "HTTP_ERROR"
        result["message"] = _error_message(raw, content_type)
        return result

    if content_type == "JSON":
        try:
            result["data"] = json.loads(raw.decode("utf-8-sig"))
            result["classification"] = "JSON_VALIDO"
            result["message"] = "JSON interpretado correctamente."
        except (ValueError, UnicodeDecodeError) as exc:
            result["classification"] = "JSON_INVALIDO"
            result["message"] = str(exc)[:300]
        return result

    if content_type == "TEXTO":
        text = raw.decode("utf-8", errors="replace").strip()
        first_line = text.splitlines()[0].strip() if text else ""
        if first_line == "OK":
            result["classification"] = "API_OK"
            result["message"] = "Respuesta correcta del protocolo MyShell."
            result["data"] = text
        elif first_line == "ERROR":
            result["classification"] = "API_ERROR"
            result["message"] = text[:500]
        else:
            result["classification"] = "TEXTO_DESCONOCIDO"
            result["message"] = "Texto recibido sin el formato esperado."
        return result

    if content_type == "HTML":
        result["classification"] = "HTML_INESPERADO"
        result["message"] = _error_message(raw, content_type)
        return result

    result["classification"] = "CONTENIDO_DESCONOCIDO"
    result["message"] = "Formato de respuesta no reconocido."
    return result


def print_diagnostic(result: Mapping[str, Any]) -> None:
    """Imprime metadatos y clasificación, nunca el cuerpo completo."""
    print("\n========== DIAGNÓSTICO HTTP ==========")
    print("Estado HTTP:", result.get("status", "desconocido"))
    print("Tipo de contenido:", result.get("content_type", "desconocido"))
    print("Tamaño:", result.get("size", 0), "bytes")
    print("Clasificación:", result.get("classification", "DESCONOCIDA"))
    print("Descripción:", result.get("message", ""))

    indicators = result.get("antibot_indicators") or []
    if indicators:
        print("Indicadores anti-bots:", ", ".join(indicators))

    print("======================================\n")
