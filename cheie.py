"""Cheile de Slack, în .env (permisiuni 600). Nu se afișează niciodată, doar numele și dacă există."""

import os
from pathlib import Path

ENV = Path(__file__).parent / ".env"


def citeste() -> dict[str, str]:
    if not ENV.exists():
        return {}
    out = {}
    for line in ENV.read_text().splitlines():
        if "=" in line and not line.lstrip().startswith("#"):
            k, v = line.split("=", 1)
            out[k.strip()] = v.strip()
    return out


def scrie(nume: str, valoare: str) -> None:
    valori = citeste()
    valori[nume] = valoare.strip()
    ENV.write_text("".join(f"{k}={v}\n" for k, v in valori.items()))
    os.chmod(ENV, 0o600)


def ascuns(valoare: str | None) -> str:
    return f"da ({len(valoare)} caractere)" if valoare else "nu"
