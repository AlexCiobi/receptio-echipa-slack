"""Pozele de profil ale echipei: fundalul Receptio, inițiala în Bricolage, arcul căștii din logo în culoarea
departamentului. Șeful de cabinet poartă chiar semnul Receptio.

    uv run python avatare/deseneaza.py     # scrie avatare/<key>.png, 1024x1024
"""

import os
import subprocess
import sys
from pathlib import Path

AICI = Path(__file__).parent
sys.path.insert(0, str(AICI.parent))
from echipa import BRAND_BG, SEF, TOTI  # noqa: E402

SEMN = """
  <g transform="translate(142 137) scale(20)">
    <path d="M7.5 15.5a13.5 13.5 0 0 1 12-8" stroke="#8B5CF6" stroke-width="3" stroke-linecap="round" fill="none"/>
    <rect x="4" y="15" width="5" height="8" rx="2.5" fill="#8B5CF6"/>
    <path d="M14 14.5a4 4 0 0 1 4-4h11a4 4 0 0 1 4 4v7a4 4 0 0 1-4 4h-4.2l-3.4 4.2a.6.6 0 0 1-1.05-.38V25.5H18a4 4 0 0 1-4-4v-7Z"
          stroke="#FFFFFF" stroke-width="2.8" stroke-linejoin="round" fill="none"/>
    <circle cx="20.5" cy="18" r="1.7" fill="#FFFFFF"/>
    <circle cx="26.5" cy="18" r="1.7" fill="#FFFFFF"/>
  </g>"""


def svg(a) -> str:
    if a is SEF:
        interior = SEMN
    else:
        interior = f"""
  <path d="M250 560 A 300 300 0 0 1 560 250" stroke="{a.culoare}" stroke-width="64" stroke-linecap="round" fill="none"/>
  <rect x="186" y="540" width="128" height="200" rx="64" fill="{a.culoare}"/>
  <text x="560" y="700" text-anchor="middle" font-family="Bricolage Grotesque" font-weight="800"
        font-size="460" fill="#FFFFFF">{a.prenume[0]}</text>
  <circle cx="810" cy="300" r="34" fill="{a.culoare}"/>"""
    return f"""<svg xmlns="http://www.w3.org/2000/svg" width="1024" height="1024" viewBox="0 0 1024 1024">
  <rect width="1024" height="1024" fill="{BRAND_BG}"/>{interior}
</svg>"""


def main() -> None:
    env = {**os.environ, "FONTCONFIG_FILE": str(AICI / "fonts.conf")}
    for a in TOTI:
        sursa = AICI / f"{a.key}.svg"
        sursa.write_text(svg(a))
        subprocess.run(["rsvg-convert", "-w", "1024", "-h", "1024", str(sursa), "-o", str(AICI / f"{a.key}.png")],
                       check=True, env=env)
        print(a.key)


if __name__ == "__main__":
    main()
