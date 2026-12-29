#!/usr/bin/env python3
"""Pruebas locales del analizador HTTP de MyShell. No usan red ni credenciales."""
import unittest

from response_parser import parse_response


class ResponseParserTests(unittest.TestCase):
    def test_myshell_ok(self):
        result = parse_response(
            200,
            {"Content-Type": "text/plain; charset=utf-8"},
            "OK\nid=abc123",
        )
        self.assertEqual(result["classification"], "API_OK")
        self.assertEqual(result["data"], "OK\nid=abc123")

    def test_myshell_error(self):
        result = parse_response(
            200,
            {"Content-Type": "text/plain"},
            "ERROR\ncode=invalid_action",
        )
        self.assertEqual(result["classification"], "API_ERROR")

    def test_valid_json(self):
        result = parse_response(
            200,
            {"Content-Type": "application/json"},
            '{"status": "ok"}',
        )
        self.assertEqual(result["classification"], "JSON_VALIDO")
        self.assertEqual(result["data"]["status"], "ok")

    def test_antibot_html(self):
        body = (
            "<!doctype html><html><head><title>Checking your browser</title>"
            "</head><body>JavaScript required; challenge-platform</body></html>"
        )
        result = parse_response(200, {"Content-Type": "text/html"}, body)
        self.assertEqual(result["classification"], "ANTIBOT")
        self.assertTrue(result["antibot_indicators"])

    def test_unexpected_html(self):
        result = parse_response(
            200,
            {"Content-Type": "text/html"},
            "<html><head><title>Maintenance</title></head><body>Wait</body></html>",
        )
        self.assertEqual(result["classification"], "HTML_INESPERADO")
        self.assertIn("Maintenance", result["message"])

    def test_http_error(self):
        result = parse_response(
            403,
            {"Content-Type": "text/plain"},
            "Forbidden",
        )
        self.assertEqual(result["classification"], "HTTP_ERROR")

    def test_unknown_content(self):
        result = parse_response(
            200,
            {"Content-Type": "application/octet-stream"},
            b"\\x00\\x01\\x02",
        )
        self.assertEqual(result["classification"], "CONTENIDO_DESCONOCIDO")


if __name__ == "__main__":
    unittest.main(verbosity=2)
