"""Acțiunile puse la aprobare de angajați (Echipa/Acțiuni/*.json, scrise de unelte/actiune).

Un email îl trimite podul direct, de pe contact@receptio.ro (SMTP Gmail, cu parola de aplicație din .env), fără
să mai pornească vreun agent: apăsarea pe „Trimite” nu consumă din abonamentul Claude. Un pas (formular,
postare) îl face angajatul care l-a cerut, trezit în aceeași conversație.
"""

import json
import mimetypes
import smtplib
import ssl
from datetime import datetime
from email.message import EmailMessage
from email.utils import formataddr, make_msgid
from pathlib import Path

import certifi

from cheie import citeste
from echipa import ECHIPA

DOSAR = ECHIPA / "Acțiuni"
ADRESA_FIRMEI = "contact@receptio.ro"
MAX_PE_ZI = 40   # plasă pentru o greșeală în buclă; Gmail permite 500 pe zi, dar reputația adresei contează mai mult


class Neconfigurat(Exception):
    """Emailul firmei nu e legat încă (lipsește parola de aplicație)."""


def toate() -> list[dict]:
    if not DOSAR.exists():
        return []
    out = []
    for p in sorted(DOSAR.glob("*.json")):
        try:
            out.append(json.loads(p.read_text()))
        except (json.JSONDecodeError, OSError):
            continue
    return out


def citeste_una(id_: str) -> dict | None:
    p = DOSAR / f"{id_}.json"
    return json.loads(p.read_text()) if p.exists() else None


def salveaza(a: dict) -> None:
    tmp = DOSAR / f".{a['id']}.tmp"
    tmp.write_text(json.dumps(a, ensure_ascii=False, indent=1))
    tmp.rename(DOSAR / f"{a['id']}.json")


def trimise_azi() -> int:
    azi = datetime.now().strftime("%Y%m%d")
    return sum(1 for a in toate() if a["tip"] == "email" and a["stare"] == "trimis"
               and datetime.fromtimestamp(a.get("decis", 0)).strftime("%Y%m%d") == azi)


def email_configurat() -> bool:
    c = citeste()
    return bool(c.get("EMAIL_UTILIZATOR") and c.get("EMAIL_PAROLA"))


def trimite_email(a: dict) -> str:
    """Trimite emailul exact cum l-a aprobat Alexandru. Întoarce Message-ID-ul."""
    c = citeste()
    utilizator, parola = c.get("EMAIL_UTILIZATOR"), c.get("EMAIL_PAROLA")
    if not utilizator or not parola:
        raise Neconfigurat("emailul firmei nu e legat încă")
    if trimise_azi() >= MAX_PE_ZI:
        raise RuntimeError(f"am trimis deja {MAX_PE_ZI} emailuri azi; plasa de siguranță oprește restul până mâine")
    m = EmailMessage()
    m["From"] = formataddr((c.get("EMAIL_NUME", "Alexandru Ciobanu, Receptio"), ADRESA_FIRMEI))
    m["To"] = ", ".join(a["catre"])
    if a.get("cc"):
        m["Cc"] = ", ".join(a["cc"])
    m["Subject"] = a["subiect"]
    m["Reply-To"] = ADRESA_FIRMEI
    m["Message-ID"] = make_msgid(domain="receptio.ro")
    if a.get("raspuns_la"):
        m["In-Reply-To"] = m["References"] = a["raspuns_la"]
    m.set_content(a["text"])
    for cale in a.get("atasamente", []):
        p = Path(cale)
        tip = (mimetypes.guess_type(p.name)[0] or "application/octet-stream").split("/", 1)
        m.add_attachment(p.read_bytes(), maintype=tip[0], subtype=tip[1], filename=p.name)
    with smtplib.SMTP_SSL("smtp.gmail.com", 465, context=ssl.create_default_context(cafile=certifi.where()),
                          timeout=60) as s:
        s.login(utilizator, parola)
        s.send_message(m)
    return m["Message-ID"]


def noteaza(a: dict, decizie: str, dovada: str) -> None:
    """Un rând în Aprobate.md, ca să rămână urma în birou."""
    f = ECHIPA / "Aprobate.md"
    ce = (f"Email către {', '.join(a['catre'])}: „{a['subiect']}”" if a["tip"] == "email" else a["titlu"])
    rand = f"| {datetime.now():%Y-%m-%d %H:%M} | {ce} | {a.get('cine') or '?'} | {decizie} | {dovada} |\n"
    text = f.read_text() if f.exists() else "# Aprobate\n\n"
    if "| Când | Ce | Cine | Decizie | Dovadă |" not in text:
        text = text.rstrip() + "\n\n## Din Slack\n\n| Când | Ce | Cine | Decizie | Dovadă |\n|---|---|---|---|---|\n"
    f.write_text(text + rand)


def blocuri(a: dict, stare: str | None = None) -> list[dict]:
    if a["tip"] == "email":
        antet = f"Email către {', '.join(a['catre'])}"
        detalii = [f"*Subiect:* {a['subiect']}"]
        if a.get("cc"):
            detalii.append(f"*Cc:* {', '.join(a['cc'])}")
        if a.get("atasamente"):
            detalii.append("*Atașamente:* " + ", ".join(Path(x).name for x in a["atasamente"]))
        detalii.append(f"*De pe:* {ADRESA_FIRMEI}")
        da = "Trimite"
    else:
        antet = a["titlu"]
        detalii = ["*Cer OK pentru un pas care pleacă în afară*"]
        if a.get("captura"):
            detalii.append(f"*Captură:* {a['captura']}")
        da = "Fă-o"
    corp = a["text"] if len(a["text"]) <= 2600 else a["text"][:2600] + "\n…"
    out = [
        {"type": "header", "text": {"type": "plain_text", "text": antet[:150]}},
        {"type": "section", "text": {"type": "mrkdwn", "text": "\n".join(detalii)}},
        {"type": "section", "text": {"type": "mrkdwn", "text": "\n".join("> " + r for r in corp.splitlines())}},
    ]
    if stare:
        out.append({"type": "context", "elements": [{"type": "mrkdwn", "text": stare}]})
    else:
        out.append({"type": "actions", "elements": [
            {"type": "button", "action_id": "act_da", "style": "primary", "value": a["id"],
             "text": {"type": "plain_text", "text": da}},
            {"type": "button", "action_id": "act_nu", "style": "danger", "value": a["id"],
             "text": {"type": "plain_text", "text": "Respinge"}},
        ]})
    return out

