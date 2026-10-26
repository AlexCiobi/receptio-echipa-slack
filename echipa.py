"""Cine e în echipa Receptio pe Slack: un app de Slack pentru fiecare angajat, plus șeful de cabinet.

Fișele de post stau în biroul din Obsidian (`.claude/agents/`); aici e doar cum apar pe Slack.
"""

from dataclasses import dataclass
from pathlib import Path

ECHIPA = Path.home() / "Documents" / "Obsidian Vault" / "Receptio" / "Echipa"
BRAND_BG = "#1B1440"


@dataclass(frozen=True)
class Angajat:
    key: str            # cheia din .env: SLACK_<KEY>_BOT_TOKEN, SLACK_<KEY>_APP_TOKEN
    agent: str | None   # fișa de post (claude --agent); None = șeful de cabinet (sesiunea principală)
    nume: str           # cum apare pe Slack
    prenume: str
    rol: str
    culoare: str
    salut: str          # primul mesaj din chatul lui

    @property
    def env(self) -> str:
        return self.key.upper()


SEF = Angajat(
    "sef", None, "Șef de cabinet", "Șeful de cabinet", "Biroul Receptio", "#8B5CF6",
    "Bună ziua. Sunt șeful de cabinet al biroului Receptio. Îmi spuneți ce aveți nevoie și dau treaba "
    "angajatului potrivit. În canalul #echipa răspund când nu chemați pe cineva anume. Tot de aici "
    "pornesc `/sedinta`, `/aprobari` și `/demo`.",
)

ANGAJATI = [
    Angajat("radu", "radu-vanzari", "Radu · Vânzări", "Radu", "Vânzări", "#22C55E",
            "Bună ziua. Sunt Radu, de la Vânzări. Găsesc clinici din București care au nevoie de Receptio, "
            "pregătesc primul contact și țin pipeline-ul. Nu trimit nimic fără OK-ul dumneavoastră."),
    Angajat("ilinca", "ilinca-marketing", "Ilinca · Marketing", "Ilinca", "Marketing", "#EC4899",
            "Bună ziua. Sunt Ilinca, de la Marketing. Fac calendarul de conținut, ciornele de postări și "
            "scenariile video, și păzesc vocea Receptio. Nu postez nimic fără OK-ul dumneavoastră."),
    Angajat("irina", "irina-clienti", "Irina · Clienți", "Irina", "Clienți", "#06B6D4",
            "Bună ziua. Sunt Irina, de la Clienți. După fiecare demo citesc conversațiile reale și vă spun ce "
            "a mers prost; pregătesc pornirea primului pilot."),
    Angajat("victor", "victor-finante", "Victor · Finanțe", "Victor", "Finanțe și achiziții", "#EAB308",
            "Bună ziua. Sunt Victor, de la Finanțe și achiziții. Țin evidența cheltuielilor, a creditelor și a "
            "abonamentelor, fac grila de prețuri și caut finanțări. Nu cumpăr nimic."),
    Angajat("elena", "elena-juridic", "Elena · Juridic", "Elena", "Juridic și GDPR", "#A855F7",
            "Bună ziua. Sunt Elena, de la Juridic. Vă spun ce trebuie rezolvat legal înainte de primul client: "
            "GDPR, AI Act, contracte. Lucrez din surse oficiale și marchez ce trebuie să vadă un avocat."),
    Angajat("paul", "paul-operatiuni", "Paul · Operațiuni", "Paul", "Operațiuni", "#F97316",
            "Bună ziua. Sunt Paul, de la Operațiuni. Verific dacă merge totul (site, server, credit, WhatsApp, "
            "linia de voce) și vă spun pe înțeles ce nu merge și cine repară. Nu umblu la nimic."),
    Angajat("bianca", "bianca-hr", "Bianca · HR", "Bianca", "HR", "#3B82F6",
            "Bună ziua. Sunt Bianca, de la HR. Vă angajez agenți noi când aveți nevoie și îi fac pe cei de acum "
            "să lucreze mai bine, din feedbackul dumneavoastră."),
]

TOTI = [SEF, *ANGAJATI]
DUPA_KEY = {a.key: a for a in TOTI}

CANAL_ECHIPA = "echipa"
CANAL_APROBARI = "aprobari"
