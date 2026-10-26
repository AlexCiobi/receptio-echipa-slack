"""Manifestele de Slack pentru cele opt app-uri (Socket Mode: fără adresă publică, merge de pe Mac)."""

from echipa import BRAND_BG, SEF, Angajat

SCOPES_ANGAJAT = [
    "app_mentions:read", "chat:write", "im:history", "im:read", "im:write",
    "reactions:write", "users:read", "channels:read", "files:write",
]
SCOPES_SEF = SCOPES_ANGAJAT + [
    "channels:history", "channels:manage", "channels:join", "chat:write.public", "commands",
]

COMENZI = [
    {"command": "/sedinta", "description": "Ședința echipei: fiecare raportează, ies deciziile", "should_escape": False},
    {"command": "/aprobari", "description": "Ce așteaptă OK-ul tău", "should_escape": False},
    {"command": "/demo", "description": "Pregătirea pentru un demo", "usage_hint": "[cu cine, când]", "should_escape": False},
]


def manifest(a: Angajat) -> dict:
    sef = a is SEF
    m = {
        "display_information": {
            "name": a.nume,
            "description": f"{a.rol}, Receptio" if not sef else "Biroul Receptio: împarte treaba echipei",
            "background_color": BRAND_BG,
        },
        "features": {
            "app_home": {
                "home_tab_enabled": False,
                "messages_tab_enabled": True,
                "messages_tab_read_only_enabled": False,
            },
            # Numele scurt (cel cu @) acceptă doar litere fără diacritice; numele întreg rămâne al app-ului.
            "bot_user": {"display_name": "Cabinet" if sef else a.prenume, "always_online": True},
        },
        "oauth_config": {"scopes": {"bot": SCOPES_SEF if sef else SCOPES_ANGAJAT}},
        "settings": {
            "event_subscriptions": {
                "bot_events": ["app_mention", "message.im"] + (["message.channels"] if sef else []),
            },
            "interactivity": {"is_enabled": True},
            "org_deploy_enabled": False,
            "socket_mode_enabled": True,
            "token_rotation_enabled": False,
        },
    }
    if sef:
        m["features"]["slash_commands"] = COMENZI
    return m
