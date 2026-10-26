"""Primitor local de chei: browserul trimite o cheie aici și ea ajunge direct în .env.

Așa o cheie copiată din pagina de setări Slack nu trece prin chat sau prin terminal.
Ascultă doar pe 127.0.0.1. Pornește-l, folosește-l, oprește-l.

    uv run python primitor.py      # ascultă pe 127.0.0.1:8799
    fetch("http://127.0.0.1:8799/cheie", {method: "POST", body: JSON.stringify({nume, valoare})})
"""

import json
import re
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

from cheie import ascuns, scrie

NUME_PERMIS = re.compile(r"^(SLACK_[A-Z_]+|EMAIL_PAROLA)$")
PREFIXE = ("xoxb-", "xapp-", "xoxe.xoxp-", "xoxe-")
PAROLA_APLICATIE = re.compile(r"^[a-z]{16}$")   # parola de aplicație Google: 16 litere


class Primitor(BaseHTTPRequestHandler):
    def _antet(self, cod: int) -> None:
        self.send_response(cod)
        self.send_header("Access-Control-Allow-Origin", "*")
        self.send_header("Access-Control-Allow-Methods", "POST, OPTIONS")
        self.send_header("Access-Control-Allow-Headers", "Content-Type")
        self.send_header("Access-Control-Allow-Private-Network", "true")
        self.send_header("Content-Type", "application/json")
        self.end_headers()

    def do_OPTIONS(self) -> None:  # noqa: N802 - numele cerut de http.server
        self._antet(204)

    def do_POST(self) -> None:  # noqa: N802
        try:
            date = json.loads(self.rfile.read(int(self.headers.get("Content-Length", 0))))
            nume, valoare = date["nume"], date["valoare"].strip()
            if nume == "EMAIL_PAROLA":
                valoare = valoare.replace(" ", "")
                if not PAROLA_APLICATIE.match(valoare):
                    raise ValueError("parola de aplicație are 16 litere")
            elif not NUME_PERMIS.match(nume) or not valoare.startswith(PREFIXE):
                raise ValueError("nume sau cheie neașteptată")
            scrie(nume, valoare)
            print(f"primit {nume}: {ascuns(valoare)}", flush=True)
            self._antet(200)
            self.wfile.write(b'{"ok": true}')
        except Exception as e:  # noqa: BLE001 - orice eroare se întoarce browserului
            print(f"refuzat: {e}", flush=True)
            self._antet(400)
            self.wfile.write(json.dumps({"ok": False, "eroare": str(e)}).encode())

    def log_message(self, *args) -> None:
        pass


if __name__ == "__main__":
    print("primitorul ascultă pe 127.0.0.1:8799", flush=True)
    ThreadingHTTPServer(("127.0.0.1", 8799), Primitor).serve_forever()
