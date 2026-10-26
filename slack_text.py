"""Textul agenților (Markdown) pe înțelesul Slack (mrkdwn), tăiat în mesaje de mărime rezonabilă."""

import re

MAX = 3500


def din_markdown(text: str) -> str:
    linii, tabel, out = text.splitlines(), [], []

    def goleste_tabel() -> None:
        if tabel:
            out.append("```")
            out.extend(l for l in tabel if not re.match(r"^\|\s*:?-{2,}", l))
            out.append("```")
            tabel.clear()

    for linie in linii:
        if linie.lstrip().startswith("|"):
            tabel.append(linie.strip())
            continue
        goleste_tabel()
        linie = re.sub(r"^#{1,6}\s+(.*)$", r"*\1*", linie)
        out.append(linie)
    goleste_tabel()

    text = "\n".join(out)
    text = re.sub(r"\*\*(.+?)\*\*", r"*\1*", text)
    text = re.sub(r"(?<!\!)\[([^\]]+)\]\((https?://[^)\s]+)\)", r"<\2|\1>", text)
    text = re.sub(r"\[\[([^\]|]+)(\|[^\]]+)?\]\]", r"_\1_", text)
    return text.strip()


def bucati(text: str) -> list[str]:
    """Taie la paragrafe, ca un mesaj lung să ajungă în câteva mesaje întregi."""
    if len(text) <= MAX:
        return [text] if text else []
    parti, curent = [], ""
    for paragraf in text.split("\n\n"):
        while len(paragraf) > MAX:
            parti.append(paragraf[:MAX])
            paragraf = paragraf[MAX:]
        if len(curent) + len(paragraf) + 2 > MAX:
            parti.append(curent)
            curent = paragraf
        else:
            curent = f"{curent}\n\n{paragraf}" if curent else paragraf
    if curent:
        parti.append(curent)
    # Un bloc de cod tăiat în două se închide la capătul bucății și se redeschide în următoarea.
    reparate, deschis = [], False
    for p in parti:
        if deschis:
            p = "```\n" + p
        deschis = p.count("```") % 2 == 1
        reparate.append(p + "\n```" if deschis else p)
    return reparate
