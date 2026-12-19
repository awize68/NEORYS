"""Envoi de SMS aux familles (absences). L'opérateur est choisi par l'établissement : rien n'est codé en dur.

`NEORYS_SMS_PROVIDER` : `none` (pas de SMS), `log` (journal seulement, pour les essais) ou `http` (passerelle de
l'opérateur : POST JSON {"to", "text", "sender"}, jeton dans l'en-tête Authorization: Bearer).
"""
from __future__ import annotations

import json
import logging
import re
import urllib.request
from collections.abc import Callable

from app.config import get_settings

log = logging.getLogger(__name__)

Sender = Callable[[str, str], None]
SENT: list[tuple[str, str]] = []
"""Derniers SMS du fournisseur `log` (essais et tests)."""


def normalize(phone: str | None) -> str | None:
    """Numéro gardé tel quel s'il est plausible (chiffres, +, espaces) ; sinon None."""
    if not phone:
        return None
    digits = re.sub(r"[\s.\-()]", "", phone)
    return digits if re.fullmatch(r"\+?\d{8,15}", digits) else None


def ready() -> bool:
    s = get_settings()
    return s.sms_provider == "log" or (s.sms_provider == "http" and bool(s.sms_http_url))


def _http(to: str, text: str) -> None:
    s = get_settings()
    body = json.dumps({"to": to, "text": text, "sender": s.sms_sender}).encode()
    req = urllib.request.Request(s.sms_http_url, data=body, method="POST",
                                 headers={"Content-Type": "application/json",
                                          **({"Authorization": f"Bearer {s.sms_http_token}"}
                                             if s.sms_http_token else {})})
    with urllib.request.urlopen(req, timeout=15) as resp:  # noqa: S310 (adresse fixée par l'administrateur)
        if resp.status >= 300:
            raise RuntimeError(f"Passerelle SMS : HTTP {resp.status}")


def _log(to: str, text: str) -> None:
    SENT.append((to, text))
    del SENT[:-50]
    log.info("SMS (essai) à %s : %s", to, text)


def send(to: str, text: str, *, sender: Sender | None = None) -> bool:
    """True si le SMS est parti. Une erreur de l'opérateur est consignée, jamais propagée."""
    number = normalize(to)
    if number is None:
        return False
    if sender is None:
        provider = get_settings().sms_provider
        sender = _log if provider == "log" else _http if provider == "http" and ready() else None
    if sender is None:
        return False
    try:
        sender(number, text[:300])
    except Exception as exc:  # noqa: BLE001
        log.warning("SMS non envoyé : %s", exc)
        return False
    return True
