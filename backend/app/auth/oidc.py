"""Connexion par l'ENT : NEORYS est un client OpenID Connect d'un royaume Keycloak (docs/10).

Keycloak est le seul fournisseur d'identité que NEORYS connaît. C'est lui qui se branche sur les ENT et sur le
GAR (fédération d'identité, en OIDC ou en SAML) et qui ne transmet que les attributs utiles : identifiant opaque,
UAI, profil, classes, matières, prénom et nom.

Flux « code d'autorisation » avec PKCE, sans état côté serveur :
1. `start` renvoie l'URL de Keycloak et un jeton de flux signé (vérificateur PKCE, `state`, `nonce`), que le
   navigateur garde le temps de l'aller-retour (sessionStorage) ;
2. Keycloak renvoie le navigateur sur /connexion/ent?code=...&state=... ;
3. `exchange` vérifie le jeton de flux et le `state`, échange le code (avec le secret du client et le vérificateur),
   puis valide le jeton d'identité (signature par les clés publiques du royaume, émetteur, audience, nonce).
"""
from __future__ import annotations

import base64
import hashlib
import secrets
import time
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from typing import Any
from urllib.parse import urlencode

import httpx
import jwt

from app.config import Settings, get_settings

FLOW_TTL = timedelta(minutes=10)
_CACHE_TTL = 3600.0


class OidcError(Exception):
    """Échec de la connexion ENT ; le message est montré à l'utilisateur."""

    def __init__(self, message: str, status: int = 401):
        super().__init__(message)
        self.status = status


@dataclass
class _Cached:
    value: Any
    at: float


_cache: dict[str, _Cached] = {}
_transport: httpx.BaseTransport | None = None
"""Remplacé par les tests (httpx.MockTransport) : aucun Keycloak n'est nécessaire pour les tester."""


def _client(s: Settings) -> httpx.Client:
    return httpx.Client(timeout=s.oidc_http_timeout, transport=_transport)


def reset_cache() -> None:
    _cache.clear()


def _get_json(url: str, s: Settings) -> dict:
    hit = _cache.get(url)
    if hit and time.monotonic() - hit.at < _CACHE_TTL:
        return hit.value
    try:
        with _client(s) as c:
            r = c.get(url)
            r.raise_for_status()
            data = r.json()
    except httpx.HTTPError as exc:
        raise OidcError(f"Le service de connexion ENT ne répond pas ({url}).", 502) from exc
    _cache[url] = _Cached(data, time.monotonic())
    return data


def discovery(s: Settings | None = None) -> dict:
    s = s or get_settings()
    if not s.oidc_enabled or not s.oidc_issuer:
        raise OidcError("La connexion par l'ENT n'est pas activée sur ce serveur.", 404)
    return _get_json(s.oidc_issuer.rstrip("/") + "/.well-known/openid-configuration", s)


def _b64url(b: bytes) -> str:
    return base64.urlsafe_b64encode(b).rstrip(b"=").decode()


def start(redirect_uri: str, s: Settings | None = None) -> dict[str, str]:
    """URL d'autorisation Keycloak et jeton de flux à rendre à `exchange`."""
    s = s or get_settings()
    meta = discovery(s)
    verifier = _b64url(secrets.token_bytes(32))
    state, nonce = _b64url(secrets.token_bytes(16)), _b64url(secrets.token_bytes(16))
    params = {"response_type": "code", "client_id": s.oidc_client_id, "redirect_uri": redirect_uri,
              "scope": "openid", "state": state, "nonce": nonce,
              "code_challenge": _b64url(hashlib.sha256(verifier.encode()).digest()),
              "code_challenge_method": "S256"}
    if s.oidc_idp_hint:
        params["kc_idp_hint"] = s.oidc_idp_hint
    now = datetime.now(UTC)
    flow = jwt.encode({"typ": "oidc-flow", "state": state, "nonce": nonce, "verifier": verifier,
                       "redirect_uri": redirect_uri, "iat": now, "exp": now + FLOW_TTL},
                      s.jwt_secret, algorithm="HS256")
    return {"authorization_url": meta["authorization_endpoint"] + "?" + urlencode(params), "flow": flow}


def exchange(code: str, state: str, flow: str, s: Settings | None = None) -> tuple[dict[str, Any], str]:
    """Échange le code contre les jetons ; renvoie les attributs validés du jeton d'identité et l'URL de
    déconnexion de Keycloak (indispensable sur un poste partagé : sinon la session ENT reste ouverte)."""
    s = s or get_settings()
    try:
        f = jwt.decode(flow, s.jwt_secret, algorithms=["HS256"])
    except jwt.PyJWTError as exc:
        raise OidcError("La connexion a expiré : recommence depuis l'écran de connexion.") from exc
    if f.get("typ") != "oidc-flow" or not secrets.compare_digest(f.get("state", ""), state):
        raise OidcError("Réponse de connexion inattendue : recommence depuis l'écran de connexion.")
    meta = discovery(s)
    try:
        with _client(s) as c:
            r = c.post(meta["token_endpoint"], data={
                "grant_type": "authorization_code", "code": code, "redirect_uri": f["redirect_uri"],
                "code_verifier": f["verifier"]}, auth=(s.oidc_client_id, s.oidc_client_secret))
    except httpx.HTTPError as exc:
        raise OidcError("Le service de connexion ENT ne répond pas.", 502) from exc
    if r.status_code != 200:
        try:
            reason = r.json().get("error", r.status_code)
        except ValueError:
            reason = r.status_code
        raise OidcError(f"Le service de connexion ENT a refusé la connexion ({reason}).")
    id_token = r.json().get("id_token")
    if not id_token:
        raise OidcError("Le service de connexion ENT n'a pas renvoyé de jeton d'identité.")
    claims = validate_id_token(id_token, f["nonce"], s, meta)
    logout = ""
    if meta.get("end_session_endpoint"):
        origin = f["redirect_uri"].split("/connexion/")[0]
        logout = meta["end_session_endpoint"] + "?" + urlencode({
            "client_id": s.oidc_client_id, "id_token_hint": id_token,
            "post_logout_redirect_uri": origin + "/connexion"})
    return claims, logout


def validate_id_token(id_token: str, nonce: str, s: Settings, meta: dict) -> dict[str, Any]:
    keys = jwt.PyJWKSet.from_dict(_get_json(meta["jwks_uri"], s))
    try:
        kid = jwt.get_unverified_header(id_token).get("kid")
        key = next((k for k in keys.keys if k.key_id == kid), None)
        if key is None:  # rotation des clés du royaume : on relit le jeu de clés une fois
            _cache.pop(meta["jwks_uri"], None)
            keys = jwt.PyJWKSet.from_dict(_get_json(meta["jwks_uri"], s))
            key = next(k for k in keys.keys if k.key_id == kid)
        claims = jwt.decode(id_token, key, algorithms=["RS256", "PS256", "ES256"], audience=s.oidc_client_id,
                            issuer=meta["issuer"], leeway=30)
    except (jwt.PyJWTError, StopIteration) as exc:
        raise OidcError("Jeton d'identité invalide.") from exc
    if not secrets.compare_digest(str(claims.get("nonce", "")), nonce):
        raise OidcError("Jeton d'identité rejoué ou inattendu.")
    return claims
