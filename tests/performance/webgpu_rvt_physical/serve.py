"""Serve only a verified portable benchmark tree on loopback (stdlib only)."""

from __future__ import annotations

import argparse
import hashlib
import json
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import urlsplit


def verify(root: Path) -> dict:
    manifest = json.loads((root / "bundle-manifest.json").read_text(encoding="utf-8"))
    assert manifest["schema"] == "rvtphys-bundle/1"
    entries = manifest["assets"]
    assert len(entries) == len({row["path"] for row in entries})
    for row in entries:
        path = root / row["path"]
        if (
            path.is_symlink()
            or not path.is_file()
            or not path.resolve().is_relative_to(root.resolve())
        ):
            raise ValueError("Invalid asset path")
        payload = path.read_bytes()
        if len(payload) != row["size"] or hashlib.sha256(payload).hexdigest() != row["sha256"]:
            raise ValueError("Bundle integrity failed")
    return manifest


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--port", type=int, default=8765)
    args = parser.parse_args()
    root = Path(__file__).resolve().parent
    manifest = verify(root)
    allowed = {"/" + row["path"] for row in manifest["assets"]} | {"/bundle-manifest.json", "/"}

    class Handler(SimpleHTTPRequestHandler):
        extensions_map = {
            **SimpleHTTPRequestHandler.extensions_map,
            ".mjs": "text/javascript",
            ".js": "text/javascript",
            ".wasm": "application/wasm",
        }

        def __init__(self, *args, **kwargs):
            super().__init__(*args, directory=str(root), **kwargs)

        def end_headers(self):
            self.send_header("Cross-Origin-Opener-Policy", "same-origin")
            self.send_header("Cross-Origin-Embedder-Policy", "require-corp")
            self.send_header("Cross-Origin-Resource-Policy", "same-origin")
            self.send_header("X-Content-Type-Options", "nosniff")
            self.send_header("Cache-Control", "no-store")
            self.send_header(
                "Content-Security-Policy",
                "default-src 'self'; script-src 'self' 'unsafe-eval' 'wasm-unsafe-eval'; "
                "worker-src 'self' blob:; connect-src 'self'; style-src 'self' 'unsafe-inline'; "
                "object-src 'none'; base-uri 'none'; form-action 'none'",
            )
            super().end_headers()

        def do_GET(self):
            if self.headers.get("Host") not in {f"127.0.0.1:{args.port}", f"localhost:{args.port}"}:
                self.send_error(403)
            elif urlsplit(self.path).path not in allowed:
                self.send_error(404)
            else:
                super().do_GET()

        def do_HEAD(self):
            if self.headers.get("Host") not in {f"127.0.0.1:{args.port}", f"localhost:{args.port}"}:
                self.send_error(403)
            elif urlsplit(self.path).path not in allowed:
                self.send_error(404)
            else:
                super().do_HEAD()

        def log_message(self, *_args):
            pass

    with ThreadingHTTPServer(("127.0.0.1", args.port), Handler) as server:
        print(f"Pacote verificado. Abra http://127.0.0.1:{args.port}/ no Chrome/Edge.")
        print("Para encerrar, pressione Ctrl+C.", flush=True)
        try:
            server.serve_forever()
        except KeyboardInterrupt:
            pass


if __name__ == "__main__":
    main()
