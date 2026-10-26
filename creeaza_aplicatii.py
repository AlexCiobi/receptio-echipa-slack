"""Creează cele opt app-uri de Slack din manifeste, cu cheia de configurare (SLACK_CONFIG_TOKEN).

Cheia de configurare se face pe https://api.slack.com/apps („Your App Configuration Tokens”) și
expiră în 12 ore. Scriptul ține minte id-ul fiecărui app în .env (SLACK_<KEY>_APP_ID), deci a doua
rulare actualizează manifestul în loc să facă un app nou.

    uv run python creeaza_aplicatii.py
"""

import certificate  # noqa: F401  (înainte de orice HTTPS)
import json
import sys
import time
import urllib.error
import urllib.parse
import urllib.request

from cheie import citeste, scrie
from echipa import TOTI
from manifeste import manifest


def api(metoda: str, token: str, **campuri) -> dict:
    data = urllib.parse.urlencode({k: json.dumps(v) if isinstance(v, dict) else v for k, v in campuri.items()}).encode()
    req = urllib.request.Request(f"https://slack.com/api/{metoda}", data=data,
                                 headers={"Authorization": f"Bearer {token}"})
    for _ in range(10):
        try:
            with urllib.request.urlopen(req, timeout=30) as r:
                return json.loads(r.read())
        except urllib.error.HTTPError as e:
            if e.code != 429:
                raise
            asteapta = int(e.headers.get("Retry-After", "30"))
            print(f"  Slack cere o pauză de {asteapta} s", flush=True)
            time.sleep(asteapta + 1)
    raise RuntimeError("Slack refuză în continuare (429)")


def main() -> None:
    token = citeste().get("SLACK_CONFIG_TOKEN")
    if not token:
        sys.exit("Lipsește SLACK_CONFIG_TOKEN în .env")
    for a in TOTI:
        app_id = citeste().get(f"SLACK_{a.env}_APP_ID")
        m = manifest(a)
        if app_id:
            r = api("apps.manifest.update", token, app_id=app_id, manifest=m)
            print(f"{a.nume}: actualizat {app_id}" if r.get("ok") else f"{a.nume}: EROARE {r}")
            continue
        r = api("apps.manifest.create", token, manifest=m)
        if not r.get("ok"):
            print(f"{a.nume}: EROARE {r.get('error')} {r.get('errors', '')}")
            continue
        scrie(f"SLACK_{a.env}_APP_ID", r["app_id"])
        print(f"{a.nume}: creat {r['app_id']}")


if __name__ == "__main__":
    main()
