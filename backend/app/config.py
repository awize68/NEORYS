from __future__ import annotations

from functools import lru_cache
from pathlib import Path

from pydantic_settings import BaseSettings, SettingsConfigDict


def _default_data_dir() -> Path:
    # backend/app/config.py -> racine du dépôt / data (en Docker, /data est monté)
    here = Path(__file__).resolve()
    for candidate in (Path("/data"), here.parents[2] / "data"):
        if (candidate / "packs").exists():
            return candidate
    return here.parents[2] / "data"


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_prefix="NEORYS_", env_file=".env", extra="ignore")

    database_url: str = "postgresql+psycopg://neorys:neorys@localhost:5432/neorys"
    data_dir: Path = _default_data_dir()
    default_pack: str = "maths-equations-inequations-1"

    jwt_secret: str = "dev-only-secret-change-me-in-production-please"
    jwt_ttl_minutes: int = 12 * 60
    demo_mode: bool = True
    """Affiche les comptes de démonstration sur l'écran de connexion et autorise la réinitialisation."""
    demo_password: str = "demo"

    llm_provider: str = "offline"
    """`offline` : réponses enregistrées, aucun appel réseau (plan B de la démo) ; `anthropic` : API Claude
    (clé lue dans la variable d'environnement ANTHROPIC_API_KEY, jamais dans le dépôt)."""
    anthropic_model: str = "claude-opus-5-5"
    anthropic_effort: str = "high"
    llm_recordings_dir_override: Path | None = None

    storage_dir: Path = Path(__file__).resolve().parents[1] / "var" / "resources"
    """Fichiers importés par les enseignants (hors du dépôt ; volume dédié sous Docker)."""
    max_upload_mb: int = 20

    cors_origins: list[str] = ["http://localhost:5173", "http://127.0.0.1:5173"]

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
