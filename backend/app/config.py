from __future__ import annotations

from functools import lru_cache
from pathlib import Path

from pydantic import AliasChoices, Field
from pydantic_settings import BaseSettings, SettingsConfigDict


def _default_data_dir() -> Path:
    # backend/app/config.py -> racine du dépôt / data (en Docker, /data est monté)
    here = Path(__file__).resolve()
    for candidate in (Path("/data"), here.parents[2] / "data"):
        if (candidate / "packs").exists():
            return candidate
    return here.parents[2] / "data"


def _env(*names: str) -> AliasChoices:
    """Accepte NOM et NEORYS_NOM (la forme sans préfixe est celle documentée dans .env.example)."""
    return AliasChoices(*[v for n in names for v in (n.upper(), f"NEORYS_{n.upper()}")])


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_prefix="NEORYS_", env_file=".env", extra="ignore",
                                      populate_by_name=True)

    database_url: str = "postgresql+psycopg://neorys:neorys@localhost:5432/neorys"
    """Compte APPLICATIF. En production : un compte dédié (ex. neorys_app) pour que la RLS s'applique."""
    migration_database_url: str | None = None
    """Compte PROPRIÉTAIRE des tables, pour les migrations et `ensure-app-role` ; vide : `database_url`."""
    data_dir: Path = _default_data_dir()
    default_pack: str = "maths-equations-inequations-1"

    jwt_secret: str = "dev-only-secret-change-me-in-production-please"
    jwt_ttl_minutes: int = 12 * 60
    demo_mode: bool = True
    """Affiche les comptes de démonstration sur l'écran de connexion et autorise la réinitialisation."""
    demo_password: str = "demo"

    # Les variables LLM s'écrivent sans préfixe (LLM_PROVIDER, OLLAMA_MODEL...) ou avec (NEORYS_LLM_PROVIDER...).
    llm_provider: str = Field("offline", validation_alias=_env("llm_provider"))
    """`offline` (ou `replay`) : réponses enregistrées, aucun appel réseau (plan B de la démo) ;
    `ollama` : modèle local (Qwen) ; `openai_compat` : toute API compatible OpenAI ;
    `anthropic` : API Claude (clé dans ANTHROPIC_API_KEY, jamais dans le dépôt)."""
    exam_llm_provider: str = Field("", validation_alias=_env("exam_llm_provider"))
    """Fournisseur qui prépare les corrigés des annales (S10) : en général un LLM distant (`anthropic`,
    `openai_compat`) ; vide : le même que `llm_provider`. Le profil légal du pays peut l'interdire."""
    exam_llm_model: str = Field("", validation_alias=_env("exam_llm_model"))
    llm_timeout_seconds: float = Field(1800.0, validation_alias=_env("llm_timeout_seconds"))
    """Délai maximal d'UN appel au modèle. Sur CPU, un petit Qwen met une à plusieurs minutes par appel."""
    ollama_base_url: str = Field("http://localhost:11434", validation_alias=_env("ollama_base_url", "ollama_url"))
    """Depuis le conteneur backend : http://host.docker.internal:11434 (Ollama lancé sous Windows)."""
    ollama_model: str = Field("qwen3.5:9b", validation_alias=_env("ollama_model"))
    """Qwen 3.5 9B (Q4_K_M, ~6,5 Go) ; repli sur une machine modeste : qwen3:4b."""
    ollama_endpoint: str = Field("generate", validation_alias=_env("ollama_endpoint"))
    """`generate` (défaut) : respecte le schéma JSON même sans réflexion ; `chat` pour les versions corrigées."""
    ollama_num_ctx: int = Field(8192, validation_alias=_env("ollama_num_ctx"))
    ollama_num_predict: int = Field(0, validation_alias=_env("ollama_num_predict"))
    """Plafond de jetons d'une réponse ; 0 = celui du prompt (3 072 par appel découpé, 8 192 en un seul appel)."""
    llm_cache: bool = Field(True, validation_alias=_env("llm_cache"))
    """Réutilise une réponse déjà obtenue pour le même prompt, le même texte et le même modèle (sans rappel)."""
    llm_cache_dir: Path = Field(Path(__file__).resolve().parents[1] / "var" / "llm_cache",
                                validation_alias=_env("llm_cache_dir"))
    ollama_think: bool = Field(False, validation_alias=_env("ollama_think"))
    """Mode « thinking » de Qwen3 : désactivé pour l'extraction (plus rapide, JSON plus fiable)."""
    embed_provider: str = Field("lexical", validation_alias=_env("embed_provider"))
    """Plongements des passages de cours (recherche « RAG ») : `ollama` (bge-m3 sur le même Ollama que le
    LLM, OLLAMA_BASE_URL) ou `lexical` (repli sans modèle : tests, démo hors ligne)."""
    embed_model: str = Field("bge-m3", validation_alias=_env("embed_model"))
    embed_timeout_seconds: int = Field(120, validation_alias=_env("embed_timeout_seconds"))
    embed_batch: int = Field(16, validation_alias=_env("embed_batch"))
    """Passages envoyés par appel à /api/embed."""
    llm_repairs: int = Field(2, validation_alias=_env("llm_repairs", "ollama_repairs"))
    """Relances quand la sortie ne respecte pas le schéma (modèles locaux et compatibles OpenAI)."""
    openai_compat_base_url: str = Field("", validation_alias=_env("openai_compat_base_url"))
    """Ex. https://api.groq.com/openai/v1, https://openrouter.ai/api/v1, http://localhost:11434/v1."""
    openai_compat_api_key: str = Field("", validation_alias=_env("openai_compat_api_key"))
    openai_compat_model: str = Field("", validation_alias=_env("openai_compat_model"))
    extraction_strategy: str = Field("auto", validation_alias=_env("extraction_strategy"))
    """auto : un seul appel pour Claude, extraction ciblée (par type et par morceau) pour un modèle local ;
    `single` ou `focused` pour forcer."""
    extraction_window_chars: int = 8000
    """Taille d'un morceau (caractères). 8 000 caractères ≈ 2 500 jetons : tient avec la réponse dans num_ctx 8192."""
    anthropic_api_key: str = Field("", validation_alias=_env("anthropic_api_key"), repr=False)
    """Clé de l'API Claude (backend/.env, jamais dans le dépôt)."""
    anthropic_model: str = "claude-opus-5-5"
    anthropic_effort: str = "high"
    llm_recordings_dir_override: Path | None = None

    storage_dir: Path = Path(__file__).resolve().parents[1] / "var" / "resources"
    """Fichiers importés par les enseignants (hors du dépôt ; volume dédié sous Docker)."""
    max_upload_mb: int = 20

    # Espace Vie de classe : notifications par e-mail (lot VC1). Sans serveur SMTP, les notifications restent
    # visibles dans l'application et les e-mails sont marqués « non envoyés ».
    public_url: str = Field("", validation_alias=_env("public_url"))
    """Adresse de NEORYS vue par les familles (liens des e-mails), ex. https://neorys.mon-ecole.ma."""
    smtp_host: str = Field("", validation_alias=_env("smtp_host"))
    smtp_port: int = Field(587, validation_alias=_env("smtp_port"))
    smtp_username: str = Field("", validation_alias=_env("smtp_username"))
    smtp_password: str = Field("", validation_alias=_env("smtp_password"), repr=False)
    smtp_from: str = Field("", validation_alias=_env("smtp_from"))
    """Adresse d'envoi de l'établissement, ex. « Collège Atlas <vie-de-classe@college-atlas.ma> »."""
    smtp_security: str = Field("starttls", validation_alias=_env("smtp_security"))
    """`starttls` (port 587), `ssl` (port 465) ou `none` (relais local)."""
    notify_interval_seconds: int = Field(60, validation_alias=_env("notify_interval_seconds"))
    """Envoi des e-mails en attente par le serveur lui-même, toutes les N secondes ; 0 : seulement par la commande
    `python -m app.cli notify-send` (cron)."""

    # Absences et retards : SMS aux parents (docs/26-absences-retards.md). L'opérateur est à négocier avec
    # l'établissement : `none` (aucun SMS), `log` (écrit dans le journal, pour les essais) ou `http` (passerelle
    # de l'opérateur, appelée en POST JSON {"to", "text", "sender"} avec le jeton en en-tête Authorization).
    sms_provider: str = Field("none", validation_alias=_env("sms_provider"))
    sms_http_url: str = Field("", validation_alias=_env("sms_http_url"))
    sms_http_token: str = Field("", validation_alias=_env("sms_http_token"), repr=False)
    sms_sender: str = Field("NEORYS", validation_alias=_env("sms_sender"))

    cors_origins: list[str] = ["http://localhost:5173", "http://127.0.0.1:5173"]

    # Connexion par l'ENT, via Keycloak (OpenID Connect). Désactivée par défaut : comptes locaux seulement.
    oidc_enabled: bool = Field(False, validation_alias=_env("oidc_enabled"))
    oidc_issuer: str = Field("", validation_alias=_env("oidc_issuer"))
    """URL du royaume Keycloak, telle que le navigateur la voit, ex. http://192.168.1.20:8080/realms/neorys."""
    oidc_client_id: str = Field("neorys", validation_alias=_env("oidc_client_id"))
    oidc_client_secret: str = Field("", validation_alias=_env("oidc_client_secret"))
    oidc_idp_hint: str = Field("", validation_alias=_env("oidc_idp_hint"))
    """Alias du fournisseur d'identité Keycloak (ENT, GAR) vers lequel envoyer directement l'utilisateur."""
    oidc_button_label: str = Field("Se connecter avec l'ENT", validation_alias=_env("oidc_button_label"))
    oidc_provider_name: str = Field("ent", validation_alias=_env("oidc_provider_name"))
    """Espace de nommage des identifiants opaques (IDO) reçus : deux sources différentes ne se mélangent pas."""
    oidc_student_name: str = Field("prenom_initiale", validation_alias=_env("oidc_student_name"))
    """Nom d'élève conservé : `prenom_initiale` (Inès D.), `prenom` ou `complet`. Minimisation RGPD."""
    oidc_role_map: str = Field("National_elv=student,National_ens=teacher,National_doc=teacher,National_tut=parent",
                               validation_alias=_env("oidc_role_map"))
    """Profils ENT/GAR acceptés et rôle NEORYS correspondant (élève, enseignant, parent). Les autres (personnels de
    direction, vie scolaire...) sont refusés pour l'instant."""
    oidc_discipline_map: str = Field("MATH=mathematiques,FRANC=francais", validation_alias=_env("oidc_discipline_map"))
    """Matière ENT (fragment du libellé ou du code, sans accent) -> discipline NEORYS. Un enseignant reçoit un cours
    par classe et par discipline qui a un pack installé, sans rien saisir."""
    oidc_http_timeout: float = 10.0

    # Traces xAPI (Experience API 1.0.3), écrites en même temps que les traces d'apprentissage.
    xapi_enabled: bool = Field(True, validation_alias=_env("xapi_enabled"))
    xapi_iri_base: str = Field("https://xapi.neorys.fr", validation_alias=_env("xapi_iri_base"))
    xapi_pseudonym_key: str = Field("", validation_alias=_env("xapi_pseudonym_key"))
    """Clé du pseudonyme des élèves dans les traces (HMAC). Vide : dérivée de NEORYS_JWT_SECRET. À ne jamais changer
    une fois des traces exportées, sinon les élèves changent de pseudonyme."""
    xapi_include_responses: bool = Field(False, validation_alias=_env("xapi_include_responses"))
    """Recopier les lignes écrites par l'élève dans la trace. Désactivé : le modèle appris n'en a pas besoin."""
    xapi_lrs_url: str = Field("", validation_alias=_env("xapi_lrs_url"))
    """LRS externe (Ralph, Learning Locker...), ex. https://lrs.example/xAPI. Vide : les traces restent en base."""
    xapi_lrs_username: str = Field("", validation_alias=_env("xapi_lrs_username"))
    xapi_lrs_password: str = Field("", validation_alias=_env("xapi_lrs_password"))

    @property
    def pack_dir(self) -> Path:
        return self.data_dir / "packs" / self.default_pack

    @property
    def llm_recordings_dir(self) -> Path:
        return self.llm_recordings_dir_override or self.data_dir / "llm_recordings"

    @property
    def demo_dir(self) -> Path:
        return self.data_dir / "demo"


@lru_cache
def get_settings() -> Settings:
    return Settings()
