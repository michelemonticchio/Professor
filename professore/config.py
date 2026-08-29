"""Configurazione centralizzata, caricata da .env."""
from functools import lru_cache

from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", extra="ignore")

    anthropic_api_key: str = ""

    # Routing dei modelli: task diversi hanno esigenze di capacità diverse.
    # Tenere i task massivi (dedup, grading) su Haiku è ciò che rende
    # sostenibile il costo su corsi da migliaia di pagine.
    model_teacher: str = "claude-sonnet-5"
    model_extractor: str = "claude-sonnet-5"
    model_cheap: str = "claude-haiku-4-5-20251001"

    database_url: str = "postgresql+psycopg://professore:professore@localhost:5432/professore"

    embedding_model: str = "intfloat/multilingual-e5-base"
    embedding_dim: int = 768
    embedding_device: str = "cpu"

    max_file_mb: int = 100
    ocr_enabled: bool = True
    # Lasciato vuoto, si deriva dalla lingua del corso; valorizzato, vince.
    ocr_lang: str = ""

    # Riconoscimento formule: off | nougat | pix2tex
    formula_recognition: str = "off"
    formula_device: str = "cpu"
    formula_density_threshold: float = 0.06
    formula_max_pages_per_doc: int = 40
    chunk_target_tokens: int = 450
    chunk_overlap_tokens: int = 60

    retrieval_top_k: int = 12
    rrf_k: int = 60

    max_job_cost_usd: float = 5.0


@lru_cache
def get_settings() -> Settings:
    return Settings()
