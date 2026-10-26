"""Podul dintre Slack și biroul Receptio.

Fiecare angajat are app-ul lui de Slack. Ce îi scrie Alexandru unui angajat în chatul lui ajunge la
`claude -p --agent <fișa lui>` rulat în biroul din Obsidian, iar răspunsul apare sub numele angajatului.
În #echipa: cine e chemat cu @ răspunde, iar fără @ răspunde șeful de cabinet (sesiunea principală,
care împarte treaba). Ședința, aprobările cu butoane și pregătirea de demo pornesc de la șeful de cabinet.

Merge pe Mac, prin Socket Mode (fără adresă publică). Agenții rulează pe abonamentul Claude al lui
Alexandru, deci cel mult două sarcini deodată.

    uv run python birou.py
"""

import certificate  # noqa: F401  (înainte de orice HTTPS)
import asyncio
import json
import logging
import os
import random
import re
import subprocess
import time
from collections import defaultdict
from datetime import datetime
from logging.handlers import RotatingFileHandler
from pathlib import Path
from urllib.parse import quote

from slack_bolt.adapter.socket_mode.async_handler import AsyncSocketModeHandler
from slack_bolt.async_app import AsyncApp

import actiuni
from aprobari import Intrare, intrari
from cheie import citeste
from echipa import ANGAJATI, CANAL_APROBARI, CANAL_ECHIPA, DUPA_KEY, ECHIPA, SEF, TOTI, Angajat
from slack_text import bucati, din_markdown

AICI = Path(__file__).parent
STARE = AICI / "state.json"
PARALEL = 2
MODEL_IMPLICIT = "sonnet"
CU_CONECTORI = {"radu-vanzari", "victor-finante"}   # au nevoie de Gmail sau Calendar
# Browserul biroului (Chrome-ul lui, pornit de serviciul ro.receptio.browser): formulare, LinkedIn, site-uri.
CU_BROWSER = {"radu-vanzari", "victor-finante", "ilinca-marketing", "elena-juridic"}
MCP_BROWSER = Path(__file__).parent / "mcp_browser.json"
# Fișierele trimise pe Slack pot veni doar de aici (seiful, clipurile randate, capturile browserului).
LOCURI_FISIERE = [ECHIPA.parent, Path.home() / "recepta" / "web-video" / "out", Path.home() / ".receptio-birou" / "capturi"]
PAUZA_CONVERSATIE = 30 * 60   # după atâta liniște, memoria rapidă a modelului a expirat oricum
MAX_RELUARI = 8               # o conversație lungă se reîncarcă la fiecare mesaj; după 8, pornim una nouă
TIMP_MAXIM = 30 * 60

STIL = (
    "Vorbești direct cu Alexandru, CEO-ul, pe Slack, fără intermediar. Pe Slack nu există șef de cabinet între voi: "
    "ce scrii tu ajunge exact așa la el. Te adresezi lui la persoana a doua („tu”), ca un coleg care îi răspunde "
    "șefului. Nu scrie niciodată „Iată ce îi spun lui Alexandru”, „Gata.” urmat de un raport despre el la persoana "
    "a treia sau rapoarte „pentru șeful de cabinet”; începi direct cu răspunsul. "
    "Mesajul e scurt (cel mult 10-15 rânduri), fără tabele late; lucrarea completă o pui într-o notă din birou și "
    "dai calea ei. Nu poți pune întrebări cu butoane: le scrii numerotate, cu varianta recomandată. "
    "Dacă Alexandru îți cere să-i deschizi o notă sau un fișier pe laptop, pune la finalul răspunsului, pe un rând "
    "separat, „DESCHIDE: <calea notei, relativă la biroul Echipa sau la seiful Receptio>”; o deschide podul în "
    "Obsidian pe Mac-ul lui. Ca să-i trimiți un fișier pe Slack (clip, imagine, PDF, captură), pune pe un rând separat "
    "„FIȘIER: <calea fișierului>”; podul îl încarcă în conversație. Un email sau un pas care pleacă în afară nu-l "
    "faci tu: îl pui cu unelte/actiune și apare la el cu buton. Româna simplă, fără em dash."
)

MOD_SEDINTA = (
    "[Slack, ședința echipei] Mod ședință. Nu începe lucruri noi. Uită-te în memoria ta și în dosarul tău "
    "(notele de după {ultima}). Răspunde în cel mult 8 rânduri, exact cu titlurile:\n"
    "Făcut: (ce ai predat, cu calea notei)\nÎn lucru:\nBlocat de: (ce lipsește și de la cine)\n"
    "Propun: (cel mult 2 lucruri, fiecare cu de ce)\n"
    "Pentru Alexandru: (decizii sau informații de care ai nevoie, numerotate, cu varianta ta recomandată)\n"
    "Dacă n-ai nimic de la ultima ședință, spune doar „Nimic nou” și ce ai propune să faci săptămâna asta."
)

# Primul răspuns, imediat, ca Alexandru să știe că mesajul a ajuns. Nu pornește niciun model, deci nu costă.
CONFIRMARI = [
    "Am înțeles, mă ocup acum de asta.",
    "Am primit. Mă apuc acum și revin cu răspunsul.",
    "Sigur, mă ocup. Îți scriu imediat ce e gata.",
    "Am înțeles. Lucrez la asta și revin.",
    "Am preluat. Revin aici când termin.",
]

log = logging.getLogger("birou")


class Limita(Exception):
    """Abonamentul Claude a atins limita; mesajul spune când se resetează."""


def e_limita(text: str) -> bool:
    t = text.lower()
    return "limit" in t or "out of extra usage" in t or "usage" in t and "resets" in t


def mod_de_lucru(text: str) -> tuple[str, str, str]:
    """Implicit Sonnet, cu gândire puțină. „!greu” la început = Opus, gândire multă (sarcini grele);
    „!rapid” = Haiku (întrebări simple, de zeci de ori mai ieftin)."""
    t = text.strip()
    if t.lower().startswith("!greu"):
        return "opus", "high", t[5:].strip()
    if t.lower().startswith("!rapid"):
        return "haiku", "low", t[6:].strip()
    return MODEL_IMPLICIT, "low", t


class Stare:
    def __init__(self) -> None:
        d = json.loads(STARE.read_text()) if STARE.exists() else {}
        self.sesiuni: dict[str, str] = d.get("sesiuni", {})
        self.fire: dict[str, str] = d.get("fire", {})            # "canal:ts" -> cheia angajatului
        self.aprobari: dict[str, dict] = d.get("aprobari", {})    # "nr:titlu" -> {canal, ts, decis}
        self.canale: dict[str, str] = d.get("canale", {})
        self.salutati: list[str] = d.get("salutati", [])
        self.meta: dict[str, dict] = d.get("meta", {})            # cheie -> {id, n, ultima}

    def salveaza(self) -> None:
        STARE.write_text(json.dumps(self.__dict__, ensure_ascii=False, indent=1))


class Birou:
    def __init__(self) -> None:
        chei = citeste()
        self.proprietar = chei.get("SLACK_OWNER_ID", "")
        self.apps: dict[str, AsyncApp] = {}
        self.app_tokens: dict[str, str] = {}
        for a in TOTI:
            bot, app = chei.get(f"SLACK_{a.env}_BOT_TOKEN"), chei.get(f"SLACK_{a.env}_APP_TOKEN")
            if bot and app:
                self.apps[a.key] = AsyncApp(token=bot)
                self.app_tokens[a.key] = app
            else:
                log.warning("%s n-are încă chei, nu apare pe Slack", a.nume)
        self.bot_la_angajat: dict[str, str] = {}
        self.angajat_la_bot: dict[str, str] = {}
        self.stare = Stare()
        self.sem = asyncio.Semaphore(PARALEL)
        self.lacate: dict[str, asyncio.Lock] = defaultdict(asyncio.Lock)
        self.cost_sesiuni: dict[str, float] = {}

    # ---------- Claude ----------

    async def claude(self, prompt: str, agent: str | None = None, sesiune: str | None = None,
                     model: str | None = None, efort: str = "low", conv: dict | None = None) -> tuple[str, str]:
        """Rulează un angajat. Context minim: doar setările biroului, fără plugin-urile lui Alexandru, iar
        uneltele de afară (Gmail etc.) doar la cine are nevoie de ele. Măsurat pe 26 oct: un mesaj simplu
        costa 0,20 $ pe Opus cu tot încărcat, 0,057 $ pe Sonnet cu context minim."""
        args = ["claude", "-p", "--permission-mode", "bypassPermissions", "--output-format", "json",
                "--append-system-prompt", STIL, "--model", model or MODEL_IMPLICIT, "--effort", efort,
                "--setting-sources", "project,local", "--exclude-dynamic-system-prompt-sections"]
        if agent:
            args += ["--agent", agent, "--disable-slash-commands"]
            if agent in CU_BROWSER:
                # --mcp-config ia oricâte valori după el; pus la început, nu înghite mesajul de la final.
                args[2:2] = ["--mcp-config", str(MCP_BROWSER)]
            if agent not in CU_CONECTORI:
                args += ["--strict-mcp-config"]
        if sesiune:
            args += ["--resume", sesiune]
        args.append(prompt)
        # unelte/actiune află de aici cine a cerut și în ce conversație arată butonul.
        env = dict(os.environ, **{f"BIROU_{k.upper()}": v or "" for k, v in (conv or {}).items()})
        async with self.sem:
            start = time.monotonic()
            proc = await asyncio.create_subprocess_exec(
                *args, cwd=ECHIPA, env=env, stdin=asyncio.subprocess.DEVNULL,
                stdout=asyncio.subprocess.PIPE, stderr=asyncio.subprocess.PIPE)
            try:
                out, err = await asyncio.wait_for(proc.communicate(), TIMP_MAXIM)
            except asyncio.TimeoutError:
                proc.kill()
                raise RuntimeError("a durat peste 30 de minute și am oprit-o") from None
            durata = time.monotonic() - start
        brut = out.decode(errors="replace")
        try:
            d = json.loads(brut)
        except json.JSONDecodeError:
            text = (brut + err.decode(errors="replace")).strip()
            if e_limita(text):
                raise Limita(text) from None
            if sesiune and "conversation" in text.lower():
                return await self.claude(prompt, agent, None, model, efort, conv)
            raise RuntimeError(text[-400:] or f"claude a ieșit cu codul {proc.returncode}") from None
        rezultat = (d.get("result") or "").strip()
        # La o conversație reluată, costul raportat e al întregii sesiuni; în jurnal intră doar mesajul ăsta.
        total = d.get("total_cost_usd") or 0
        sid = d.get("session_id", "")
        cost = total - self.cost_sesiuni.get(sesiune or "", 0) if sesiune == sid else total
        self.cost_sesiuni[sid] = total
        log.info("claude %s: %.0f s, %s, %.3f $ (sesiunea: %.3f $)", agent or "sef", durata, model or MODEL_IMPLICIT,
                 cost, total)
        if d.get("is_error"):
            if e_limita(rezultat):
                raise Limita(rezultat)
            if sesiune and "conversation" in rezultat.lower():
                return await self.claude(prompt, agent, None, model, efort, conv)
            raise RuntimeError(rezultat[-400:] or "eroare fără mesaj")
        return rezultat, d.get("session_id", "")

    # ---------- deschiderea notelor pe Mac ----------

    @staticmethod
    def deschide(text: str) -> tuple[str, list[str]]:
        """Scoate rândurile „DESCHIDE: …” și deschide notele în Obsidian; doar din seiful Receptio."""
        seif = ECHIPA.parent
        pastrate, deschise = [], []
        for linie in text.splitlines():
            m = re.match(r"^\s*\**DESCHIDE:\**\s*`?(.+?)`?\s*$", linie)
            if not m:
                pastrate.append(linie)
                continue
            cale = m.group(1).strip().strip('"')
            for baza in (ECHIPA, seif):
                p = (baza / cale).resolve()
                if p.exists() and (p == seif or seif in p.parents):
                    rel = p.relative_to(seif.parent)  # relativ la rădăcina seifului Obsidian
                    uri = "obsidian://open?vault=" + quote(seif.parent.name) + "&file=" + quote(str(rel))
                    subprocess.run(["open", uri], check=False)
                    deschise.append(p.name)
                    break
            else:
                pastrate.append(f"(N-am găsit nota {cale}.)")
        return "\n".join(pastrate).rstrip(), deschise

    @staticmethod
    def fisiere(text: str) -> tuple[str, list[Path], list[str]]:
        """Scoate rândurile „FIȘIER: …”. Întoarce textul rămas, fișierele bune și ce n-a mers."""
        pastrate, bune, rele = [], [], []
        for linie in text.splitlines():
            m = re.match(r"^\s*\**FI[SȘ]IER:\**\s*`?(.+?)`?\s*$", linie, re.I)
            if not m:
                pastrate.append(linie)
                continue
            p = Path(m.group(1).strip().strip('"')).expanduser()
            p = (p if p.is_absolute() else ECHIPA / p).resolve()
            if p.is_file() and any(loc in p.parents for loc in LOCURI_FISIERE) and ".env" not in p.name:
                bune.append(p)
            else:
                rele.append(m.group(1).strip())
        return "\n".join(pastrate).rstrip(), bune, rele

    async def incarca(self, a: Angajat, canal: str, fir: str | None, fisiere: list[Path]) -> None:
        for p in fisiere:
            try:
                await self.client(a).files_upload_v2(channel=canal, thread_ts=fir, file=str(p), filename=p.name,
                                                     title=p.name)
            except Exception as e:  # noqa: BLE001 - spune ce n-a mers, nu pierde mesajul
                log.exception("încărcarea %s", p)
                await self.posteaza(a, canal, f"N-am putut încărca {p.name} ({e}). E pe Mac la {p}", fir)

    # ---------- Slack ----------

    def client(self, a: Angajat):
        return self.apps[a.key].client

    async def posteaza(self, a: Angajat, canal: str, text: str, fir: str | None = None,
                       difuzeaza: bool = False) -> str | None:
        primul = None
        for i, bucata in enumerate(bucati(din_markdown(text)) or ["(fără răspuns)"]):
            r = await self.client(a).chat_postMessage(
                channel=canal, text=bucata, thread_ts=fir, unfurl_links=False, unfurl_media=False,
                reply_broadcast=bool(difuzeaza and fir and i == 0))
            primul = primul or r["ts"]
        return primul

    async def reactie(self, a: Angajat, canal: str, ts: str, nume: str, scoate: bool = False) -> None:
        try:
            if scoate:
                await self.client(a).reactions_remove(channel=canal, timestamp=ts, name=nume)
            else:
                await self.client(a).reactions_add(channel=canal, timestamp=ts, name=nume)
        except Exception:  # noqa: BLE001 - o reacție lipsă nu strică nimic
            pass

    async def raspunde(self, a: Angajat, text: str, canal: str, ts_mesaj: str, fir: str | None,
                       cheie: str, unde: str, confirma: bool = True) -> None:
        """Dă mesajul lui Alexandru angajatului și pune răspunsul pe Slack, sub numele lui."""
        if text.strip().lower() in ("nou", "conversatie noua", "conversație nouă", "/nou"):
            self.stare.sesiuni.pop(cheie, None)
            self.stare.salveaza()
            await self.posteaza(a, canal, "Am pornit o conversație nouă.", fir)
            return
        model, efort, text = mod_de_lucru(text)
        async with self.lacate[cheie]:
            await self.reactie(a, canal, ts_mesaj, "hourglass_flowing_sand")
            if confirma:
                await self.posteaza(a, canal, random.choice(CONFIRMARI), fir)
            reamintire = asyncio.create_task(self._inca_lucrez(a, canal, fir))
            try:
                sesiune, context = await self._sesiune_sau_istoric(a, cheie, canal, fir, ts_mesaj)
                rezultat, sesiune = await self.claude(
                    f"[Slack, {unde}, de la Alexandru] {context}{text}", agent=a.agent, sesiune=sesiune,
                    model=model, efort=efort,
                    conv={"angajat": a.key, "cheie": cheie, "canal": canal, "fir": fir})
                info = self.stare.meta.setdefault(cheie, {"n": 0})
                info["n"] = info.get("n", 0) + 1 if info.get("id") == sesiune else 1
                info.update(id=sesiune, ultima=time.time())
                if sesiune:
                    self.stare.sesiuni[cheie] = sesiune
                    self.stare.salveaza()
                rezultat, deschise = self.deschide(rezultat)
                if deschise:
                    rezultat += "\n\n_Am deschis pe laptop, în Obsidian: " + ", ".join(deschise) + "_"
                rezultat, de_incarcat, lipsa = self.fisiere(rezultat)
                if lipsa:
                    rezultat += "\n\n_N-am găsit sau n-am voie să trimit: " + ", ".join(lipsa) + "_"
                await self.posteaza(a, canal, rezultat, fir)
                await self.incarca(a, canal, fir, de_incarcat)
                await self.reactie(a, canal, ts_mesaj, "white_check_mark")
            except Limita as e:
                await self.posteaza(a, canal, f"Am atins limita abonamentului Claude ({e}). Scrieți-mi din nou după "
                                              "ce se resetează.", fir)
            except Exception as e:  # noqa: BLE001 - orice eroare ajunge la Alexandru, nu se pierde
                log.exception("eroare la %s", a.nume)
                await self.posteaza(a, canal, f"N-am reușit: {e}", fir)
            finally:
                reamintire.cancel()
                await self.reactie(a, canal, ts_mesaj, "hourglass_flowing_sand", scoate=True)

    async def _sesiune_sau_istoric(self, a: Angajat, cheie: str, canal: str, fir: str | None,
                                   ts_mesaj: str) -> tuple[str | None, str]:
        """Continuă conversația doar cât e ieftin (proaspătă și scurtă). Altfel pornește una nouă și îi dă
        angajatului ultimele mesaje din Slack, ca text, ca să știe despre ce era vorba."""
        info = self.stare.meta.get(cheie, {})
        sesiune = self.stare.sesiuni.get(cheie)
        if sesiune and time.time() - info.get("ultima", 0) < PAUZA_CONVERSATIE and info.get("n", 0) < MAX_RELUARI:
            return sesiune, ""
        try:
            if fir:
                msgs = (await self.client(SEF).conversations_replies(channel=canal, ts=fir, limit=50))["messages"]
            else:
                msgs = list(reversed((await self.client(a).conversations_history(channel=canal, limit=8))["messages"]))
        except Exception:  # noqa: BLE001 - fără istoric, angajatul pornește doar de la mesajul nou
            return None, ""
        linii = []
        for m in msgs[-7:]:
            if m.get("ts") == ts_mesaj or not m.get("text"):
                continue
            cine = a.prenume if m.get("bot_id") else "Alexandru"
            linii.append(f"{cine}: {m['text'][:500]}")
        if not linii:
            return None, ""
        return None, "Ultimele mesaje din conversația asta, ca să știi contextul:\n" + "\n".join(linii) + \
            "\n\nMesajul nou: "

    async def _inca_lucrez(self, a: Angajat, canal: str, fir: str | None) -> None:
        await asyncio.sleep(120)
        await self.posteaza(a, canal, "Încă lucrez la asta, e o sarcină mai lungă.", fir)

    def _de_la_alexandru(self, ev: dict) -> bool:
        return (not ev.get("subtype") and not ev.get("bot_id") and ev.get("user") == self.proprietar
                and bool(ev.get("text", "").strip()))

    # ---------- evenimente ----------

    def leaga(self) -> None:
        for key, app in self.apps.items():
            # Bolt dă ascultătorilor doar argumente cu nume cunoscute, deci angajatul intră prin închidere.
            app.event("message")(self._ascultator_mesaje(DUPA_KEY[key]))

            @app.event("app_mention")
            async def mentiune(event):  # rutarea din canale o face șeful de cabinet, din mesajul întreg
                pass

            self._butoane_actiuni(app)

        sef = self.apps.get(SEF.key)
        if not sef:
            return

        @sef.command("/sedinta")
        async def sedinta(ack, command):
            await ack("Încep ședința în #echipa. Fiecare angajat raportează în fir, apoi vin deciziile.")
            if command.get("user_id") == self.proprietar:
                asyncio.create_task(self.sedinta())

        @sef.command("/aprobari")
        async def aprobari_cmd(ack, command):
            await ack("Pun în #aprobari tot ce așteaptă OK-ul dumneavoastră.")
            if command.get("user_id") == self.proprietar:
                asyncio.create_task(self.publica_aprobari(toate=True))

        @sef.command("/demo")
        async def demo(ack, command):
            text = command.get("text", "").strip()
            await ack(f"Pregătesc demo-ul{': ' + text if text else ''}. Răspunsul vine în #echipa.")
            if command.get("user_id") == self.proprietar:
                asyncio.create_task(self.demo(text))

        @sef.action("aprob")
        async def aprob(ack, body):
            await ack()
            if body["user"]["id"] == self.proprietar:
                asyncio.create_task(self.decide(body, aprobat=True))

        @sef.action("respinge")
        async def respinge(ack, body, client):
            await ack()
            if body["user"]["id"] != self.proprietar:
                return
            await client.views_open(trigger_id=body["trigger_id"], view={
                "type": "modal", "callback_id": "respinge_motiv",
                "private_metadata": json.dumps({"cheie": body["actions"][0]["value"],
                                                "canal": body["channel"]["id"], "ts": body["message"]["ts"]}),
                "title": {"type": "plain_text", "text": "Respinge"},
                "submit": {"type": "plain_text", "text": "Respinge"},
                "close": {"type": "plain_text", "text": "Renunță"},
                "blocks": [{"type": "input", "block_id": "motiv", "label": {"type": "plain_text", "text": "De ce?"},
                            "element": {"type": "plain_text_input", "action_id": "text", "multiline": True}}],
            })

        @sef.view("respinge_motiv")
        async def motiv(ack, body, view):
            await ack()
            meta = json.loads(view["private_metadata"])
            text = view["state"]["values"]["motiv"]["text"]["value"] or ""
            asyncio.create_task(self.decide({"actions": [{"value": meta["cheie"]}], "channel": {"id": meta["canal"]},
                                             "message": {"ts": meta["ts"]}}, aprobat=False, motiv=text))

    def _butoane_actiuni(self, app: AsyncApp) -> None:
        @app.action("act_da")
        async def da(ack, body):
            await ack()
            if body["user"]["id"] == self.proprietar:
                asyncio.create_task(self.decide_actiune(body["actions"][0]["value"], aprobat=True))

        @app.action("act_nu")
        async def nu(ack, body, client):
            await ack()
            if body["user"]["id"] != self.proprietar:
                return
            await client.views_open(trigger_id=body["trigger_id"], view={
                "type": "modal", "callback_id": "act_motiv", "private_metadata": body["actions"][0]["value"],
                "title": {"type": "plain_text", "text": "Respinge"},
                "submit": {"type": "plain_text", "text": "Respinge"},
                "close": {"type": "plain_text", "text": "Renunță"},
                "blocks": [{"type": "input", "block_id": "motiv", "optional": True,
                            "label": {"type": "plain_text", "text": "Ce să schimbe? (îl refac după asta)"},
                            "element": {"type": "plain_text_input", "action_id": "text", "multiline": True}}],
            })

        @app.view("act_motiv")
        async def motiv(ack, view):
            await ack()
            text = view["state"]["values"]["motiv"]["text"]["value"] or ""
            asyncio.create_task(self.decide_actiune(view["private_metadata"], aprobat=False, motiv=text))

    def _ascultator_mesaje(self, a: Angajat):
        async def mesaj(event):
            if event.get("channel_type") == "im":
                await self._din_chat(a, event)
            elif a is SEF and event.get("channel_type") == "channel":
                await self._din_canal(event)
        return mesaj

    async def _din_chat(self, a: Angajat, ev: dict) -> None:
        if not self._de_la_alexandru(ev):
            return
        fir = ev.get("thread_ts")
        cheie = f"{a.key}:dm" + (f":{fir}" if fir else "")
        await self.raspunde(a, ev["text"], ev["channel"], ev["ts"], fir, cheie, "în chatul tău")

    async def _din_canal(self, ev: dict) -> None:
        if not self._de_la_alexandru(ev):
            return
        canal, text = ev["channel"], ev["text"]
        radacina = ev.get("thread_ts")
        fir = radacina or ev["ts"]
        chemati = [self.bot_la_angajat[u] for u in re.findall(r"<@([A-Z0-9]+)>", text) if u in self.bot_la_angajat]
        curat = re.sub(r"<@[A-Z0-9]+>\s*", "", text).strip()
        if chemati:
            alesi = list(dict.fromkeys(chemati))
        elif radacina and f"{canal}:{radacina}" in self.stare.fire:
            alesi = [self.stare.fire[f"{canal}:{radacina}"]]
        else:
            alesi = [SEF.key]
        if len(alesi) == 1:
            self.stare.fire[f"{canal}:{fir}"] = alesi[0]
            self.stare.salveaza()
        await asyncio.gather(*(self.raspunde(DUPA_KEY[k], curat or text, canal, ev["ts"], fir, f"{k}:{canal}:{fir}",
                                             "în canalul #echipa") for k in alesi))

    # ---------- ședința ----------

    async def sedinta(self) -> None:
        canal = self.stare.canale.get(CANAL_ECHIPA)
        azi = datetime.now().strftime("%Y-%m-%d")
        vechi = sorted(p.stem for p in (ECHIPA / "Ședințe").glob("20*.md") if p.stem < azi)
        ultima = vechi[-1] if vechi else "începutul echipei (prima ședință)"
        radacina = await self.posteaza(SEF, canal, f"*Ședința din {datetime.now():%d.%m.%Y}*\n"
                                                  "Fiecare raportează aici, în fir. La final vin deciziile.")
        rapoarte: dict[str, str] = {}

        async def unul(a: Angajat) -> None:
            if a.key not in self.apps:
                return
            prompt = MOD_SEDINTA.format(ultima=ultima)
            if a.key == "paul":
                prompt += " Rulează și unelte/verificare și pune verdictul într-un rând."
            try:
                rapoarte[a.key], _ = await self.claude(prompt, agent=a.agent, model="haiku")
            except Exception as e:  # noqa: BLE001
                rapoarte[a.key] = f"N-am putut raporta: {e}"
            await self.posteaza(a, canal, rapoarte[a.key], radacina)

        await asyncio.gather(*(unul(a) for a in ANGAJATI))
        toate = "\n\n".join(f"## {a.prenume} ({a.rol})\n{rapoarte.get(a.key, '(n-a raportat)')}" for a in ANGAJATI)
        prompt = (f"[Slack, ședința echipei] Ședința din {azi}. Rapoartele angajaților sunt mai jos; nu-i mai porni. "
                  f"Scrie pagina Ședințe/{azi}.md după skill-ul sedinta (secțiunea 2), apoi răspunde cu textul pentru "
                  "chat (secțiunea 3): starea produsului, deciziile numerotate cu varianta recomandată, lucrul cel mai "
                  f"important și calea paginii.\n\n{toate}")
        try:
            rezultat, _ = await self.claude(prompt, model="sonnet")
        except Exception as e:  # noqa: BLE001
            rezultat = f"N-am putut scrie concluzia ședinței: {e}"
        await self.posteaza(SEF, canal, rezultat, radacina, difuzeaza=True)

    # ---------- demo ----------

    async def demo(self, text: str) -> None:
        canal = self.stare.canale.get(CANAL_ECHIPA)
        radacina = await self.posteaza(SEF, canal, f"*Pregătire de demo*{': ' + text if text else ''}")
        try:
            rezultat, _ = await self.claude(f"/demo {text}".strip())
        except Exception as e:  # noqa: BLE001
            rezultat = f"N-am reușit pregătirea: {e}"
        self.stare.fire[f"{canal}:{radacina}"] = SEF.key
        self.stare.salveaza()
        await self.posteaza(SEF, canal, rezultat, radacina, difuzeaza=True)

    # ---------- aprobări ----------

    def _blocuri(self, e: Intrare, stare: str | None = None) -> list[dict]:
        corp = din_markdown(e.corp)
        if len(corp) > 2900:
            corp = corp[:2900] + "\n… (restul în De aprobat.md)"
        blocuri = [
            {"type": "header", "text": {"type": "plain_text", "text": f"{e.numar}. {e.titlu}"[:150]}},
            {"type": "section", "text": {"type": "mrkdwn", "text": corp or "_(fără detalii)_"}},
        ]
        if stare:
            blocuri.append({"type": "context", "elements": [{"type": "mrkdwn", "text": stare}]})
        else:
            cheie = f"{e.numar}:{e.titlu}"
            blocuri.append({"type": "actions", "elements": [
                {"type": "button", "action_id": "aprob", "style": "primary", "value": cheie,
                 "text": {"type": "plain_text", "text": "Aprob"}},
                {"type": "button", "action_id": "respinge", "style": "danger", "value": cheie,
                 "text": {"type": "plain_text", "text": "Respinge"}},
            ]})
        return blocuri

    async def publica_aprobari(self, toate: bool = False) -> None:
        canal = self.stare.canale.get(CANAL_APROBARI)
        if not canal or SEF.key not in self.apps:
            return
        actuale = {f"{e.numar}:{e.titlu}": e for e in intrari()}
        for cheie, e in actuale.items():
            vechi = self.stare.aprobari.get(cheie)
            if vechi and (vechi.get("decis") or not toate):
                continue
            r = await self.client(SEF).chat_postMessage(channel=canal, text=f"De aprobat: {e.numar}. {e.titlu}",
                                                        blocks=self._blocuri(e), unfurl_links=False,
                                                        unfurl_media=False)
            self.stare.aprobari[cheie] = {"canal": canal, "ts": r["ts"], "decis": False}
        # Ce a dispărut din fișier fără să fie decis pe Slack a fost tratat în birou.
        for cheie, info in self.stare.aprobari.items():
            if cheie not in actuale and not info.get("decis"):
                info["decis"] = True
                nr, titlu = cheie.split(":", 1)
                await self.client(SEF).chat_update(
                    channel=info["canal"], ts=info["ts"], text=f"{nr}. {titlu}",
                    blocks=self._blocuri(Intrare(int(nr), titlu, ""), "_Scoasă din listă: tratată în birou._"))
        self.stare.salveaza()

    async def decide(self, body: dict, aprobat: bool, motiv: str = "") -> None:
        cheie = body["actions"][0]["value"]
        canal, ts = body["channel"]["id"], body["message"]["ts"]
        info = self.stare.aprobari.setdefault(cheie, {"canal": canal, "ts": ts})
        if info.get("decis"):
            return
        info["decis"] = True
        self.stare.salveaza()
        nr, titlu = cheie.split(":", 1)
        e = next((x for x in intrari() if f"{x.numar}:{x.titlu}" == cheie), Intrare(int(nr), titlu, ""))
        ora = datetime.now().strftime("%H:%M")
        if aprobat:
            stare = f"*Aprobat* de Alexandru la {ora}. Se execută…"
            prompt = (f"[Slack, aprobare] Alexandru a apăsat «Aprob» pentru intrarea {nr} din De aprobat.md, «{titlu}». "
                      "Respectă condițiile scrise în intrare: dacă una nu e îndeplinită (de exemplu creditul Anthropic), "
                      "NU executa și spune ce lipsește. Altfel execut-o după skill-ul aprobari (secțiunile 2 și 3), "
                      "arhiveaz-o în Aprobate.md și spune ce s-a făcut, cu dovada.")
        else:
            stare = f"*Respins* de Alexandru la {ora}: {motiv or 'fără motiv'}"
            prompt = (f"[Slack, aprobare] Alexandru a respins intrarea {nr} din De aprobat.md, «{titlu}», cu motivul: "
                      f"«{motiv or 'fără motiv'}». Nu executa nimic din ea. Mut-o în Aprobate.md ca respinsă, cu motivul, "
                      "și trece motivul în Feedback.md pentru angajatul care a pregătit-o. Răspunde într-un rând.")
        await self.client(SEF).chat_update(channel=canal, ts=ts, text=f"{nr}. {titlu}", blocks=self._blocuri(e, stare))
        try:
            rezultat, _ = await self.claude(prompt)
        except Exception as ex:  # noqa: BLE001
            rezultat = f"N-am reușit: {ex}"
        await self.posteaza(SEF, canal, rezultat, ts)

    # ---------- acțiunile angajaților (email, pași în browser) ----------

    def _unde(self, a: dict) -> tuple[Angajat, str | None, str | None, str]:
        """Angajatul, canalul, firul și cheia conversației în care arată butonul."""
        ang = DUPA_KEY.get(a.get("cine") or "", SEF)
        c = a.get("conversatie") or {}
        return ang, c.get("canal") or None, c.get("fir") or None, c.get("cheie") or f"{ang.key}:dm"

    async def publica_actiuni(self) -> None:
        for a in actiuni.toate():
            if a["stare"] != "asteapta" or a.get("slack"):
                continue
            ang, canal, fir, _ = self._unde(a)
            if ang.key not in self.apps:
                ang = SEF
            if not canal:
                canal = (await self.client(ang).conversations_open(users=self.proprietar))["channel"]["id"]
            text = f"Cer OK: {a.get('subiect') or a.get('titlu')}"
            r = await self.client(ang).chat_postMessage(channel=canal, thread_ts=fir, text=text,
                                                        blocks=actiuni.blocuri(a), unfurl_links=False,
                                                        unfurl_media=False)
            a["slack"] = {"canal": canal, "ts": r["ts"], "app": ang.key}
            if not actiuni.email_configurat() and a["tip"] == "email":
                await self.posteaza(ang, canal, "Emailul firmei nu e legat încă, deci „Trimite” n-o să meargă până "
                                                "nu e pusă parola de aplicație (vezi README-ul podului).", fir or r["ts"])
            actiuni.salveaza(a)

    async def decide_actiune(self, id_: str, aprobat: bool, motiv: str = "") -> None:
        a = actiuni.citeste_una(id_)
        if not a or a["stare"] != "asteapta":
            return
        a["stare"], a["decis"] = "in lucru", time.time()
        actiuni.salveaza(a)
        ang, canal, fir, cheie = self._unde(a)
        s = a.get("slack", {})
        app_ang = DUPA_KEY.get(s.get("app", ""), ang)
        ora = datetime.now().strftime("%H:%M")

        async def marcheaza(stare: str) -> None:
            await self.client(app_ang).chat_update(channel=s["canal"], ts=s["ts"], text=stare,
                                                   blocks=actiuni.blocuri(a, stare))

        if not aprobat:
            a["stare"], a["motiv"] = "respins", motiv
            actiuni.salveaza(a)
            actiuni.noteaza(a, "respins", motiv or "fără motiv")
            await marcheaza(f"*Respins* la {ora}" + (f": {motiv}" if motiv else ""))
            if motiv:
                await self.raspunde(ang, f"Am respins „{a.get('subiect') or a.get('titlu')}” (acțiunea {id_}). "
                                         f"Ce să schimbi: {motiv}. Refă-o și pune-o din nou cu unelte/actiune.",
                                    s["canal"], s["ts"], fir, cheie, "aprobare respinsă", confirma=False)
            return
        if a["tip"] == "email":
            await marcheaza(f"Se trimite… ({ora})")
            try:
                mid = await asyncio.to_thread(actiuni.trimite_email, a)
            except Exception as e:  # noqa: BLE001 - butonul revine, ca să se poată încerca din nou
                log.exception("emailul %s", id_)
                a["stare"] = "asteapta"
                a.pop("decis", None)
                actiuni.salveaza(a)
                await self.client(app_ang).chat_update(channel=s["canal"], ts=s["ts"], text="Cer OK",
                                                       blocks=actiuni.blocuri(a))
                await self.posteaza(app_ang, s["canal"], f"N-a plecat: {e}", fir or s["ts"])
                return
            a["stare"], a["dovada"] = "trimis", mid
            actiuni.salveaza(a)
            actiuni.noteaza(a, "trimis", mid)
            await marcheaza(f"*Trimis* la {ora}, de pe {actiuni.ADRESA_FIRMEI}")
            return
        a["stare"] = "aprobat"
        actiuni.salveaza(a)
        actiuni.noteaza(a, "aprobat", "îl face " + ang.prenume)
        await marcheaza(f"*Aprobat* la {ora}. {ang.prenume} se ocupă.")
        await self.raspunde(ang, f"Am apăsat «Fă-o» pentru „{a['titlu']}” (acțiunea {id_}). Fă acum exact pasul "
                                 f"descris, nimic în plus:\n{a['text']}\nApoi spune-mi ce s-a întâmplat, cu dovada "
                                 "(link, număr de confirmare sau captură trimisă cu FIȘIER:).",
                            s["canal"], s["ts"], fir, cheie, "aprobare", confirma=False)

    async def paznic_actiuni(self) -> None:
        while True:
            try:
                await self.publica_actiuni()
            except Exception:  # noqa: BLE001
                log.exception("paznicul acțiunilor")
            await asyncio.sleep(3)

    async def paznic_aprobari(self) -> None:
        """Ce apare nou în De aprobat.md ajunge singur în #aprobari, cu butoane."""
        ultima = 0.0
        while True:
            try:
                fisier = ECHIPA / "De aprobat.md"
                if fisier.exists() and fisier.stat().st_mtime != ultima:
                    ultima = fisier.stat().st_mtime
                    await self.publica_aprobari()
            except Exception:  # noqa: BLE001
                log.exception("paznicul aprobărilor")
            await asyncio.sleep(20)

    # ---------- pornire ----------

    async def pregateste(self) -> None:
        """Află cine e cine, face canalele și salută în chaturi. Se poate rula de oricâte ori."""
        for key, app in self.apps.items():
            r = await app.client.auth_test()
            self.bot_la_angajat[r["user_id"]] = key
            self.angajat_la_bot[key] = r["user_id"]
        sef = self.client(SEF)
        if not self.proprietar:
            membri = await sef.users_list()
            self.proprietar = next(u["id"] for u in membri["members"] if u.get("is_primary_owner"))
            log.info("proprietarul workspace-ului: %s", self.proprietar)
        existente = {c["name"]: c["id"] for c in (await sef.conversations_list(types="public_channel", limit=500))["channels"]}
        for nume, cine in ((CANAL_ECHIPA, list(self.angajat_la_bot.values())), (CANAL_APROBARI, [])):
            if nume not in existente:
                existente[nume] = (await sef.conversations_create(name=nume))["channel"]["id"]
            canal = existente[nume]
            self.stare.canale[nume] = canal
            try:
                await sef.conversations_join(channel=canal)
            except Exception:  # noqa: BLE001
                pass
            membri = set((await sef.conversations_members(channel=canal))["members"])
            lipsa = [u for u in [self.proprietar, *cine] if u not in membri]
            if lipsa:
                await sef.conversations_invite(channel=canal, users=",".join(lipsa))
        await sef.conversations_setPurpose(channel=self.stare.canale[CANAL_ECHIPA],
                                           purpose="Echipa Receptio. Chemați pe cineva cu @, altfel răspunde șeful de cabinet.")
        await sef.conversations_setPurpose(channel=self.stare.canale[CANAL_APROBARI],
                                           purpose="Ce așteaptă OK-ul lui Alexandru. Aprob / Respinge.")
        for a in TOTI:
            if a.key in self.apps and a.key not in self.stare.salutati:
                chat = (await self.client(a).conversations_open(users=self.proprietar))["channel"]["id"]
                await self.posteaza(a, chat, a.salut)
                self.stare.salutati.append(a.key)
        self.stare.salveaza()

    async def porneste(self) -> None:
        self.leaga()
        await self.pregateste()
        for key, app in self.apps.items():
            await AsyncSocketModeHandler(app, self.app_tokens[key]).connect_async()
            log.info("%s e conectat", DUPA_KEY[key].nume)
        asyncio.create_task(self.paznic_aprobari())
        asyncio.create_task(self.paznic_actiuni())
        await asyncio.Event().wait()


def main() -> None:
    (AICI / "logs").mkdir(exist_ok=True)
    handler = RotatingFileHandler(AICI / "logs" / "birou.log", maxBytes=2_000_000, backupCount=3)
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s: %(message)s",
                        handlers=[handler, logging.StreamHandler()])
    asyncio.run(Birou().porneste())


if __name__ == "__main__":
    main()
