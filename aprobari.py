"""Intrările din De aprobat.md, citite ca să apară pe Slack cu butoane „Aprob” și „Respinge”."""

import re
from dataclasses import dataclass

from echipa import ECHIPA

FISIER = ECHIPA / "De aprobat.md"
TITLU = re.compile(r"^## (\d+)\. (.+)$")


@dataclass
class Intrare:
    numar: int
    titlu: str
    corp: str

    @property
    def cine(self) -> str:
        m = re.search(r"Pregătit de:\s*(.+)", self.corp)
        return m.group(1).strip() if m else "?"


def intrari() -> list[Intrare]:
    if not FISIER.exists():
        return []
    text = FISIER.read_text()
    # Șablonul de la început stă într-un bloc de cod; nu e o intrare.
    text = re.sub(r"```.*?```", "", text, flags=re.S)
    out, curent, corp = [], None, []
    for linie in text.splitlines():
        m = TITLU.match(linie)
        if m:
            if curent:
                out.append(Intrare(curent[0], curent[1], "\n".join(corp).strip()))
            curent, corp = (int(m.group(1)), m.group(2).strip()), []
        elif curent:
            corp.append(linie)
    if curent:
        out.append(Intrare(curent[0], curent[1], "\n".join(corp).strip()))
    return out
