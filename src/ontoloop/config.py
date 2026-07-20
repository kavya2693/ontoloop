"""Runtime configuration. Everything comes from the environment."""

from __future__ import annotations

from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_prefix="ONTOLOOP_", env_file=".env", extra="ignore")

    ollama_host: str = "http://localhost:11434"

    # Two tiers, on purpose. The extractor reads free text and has to get a lot
    # right in one pass, so it gets the larger model. The repair step is handed
    # an explicit list of what is wrong and what the legal values are, which is
    # a much smaller job, so it runs on the fast one. Benchmarks for both are in
    # benchmarks/results.md.
    extract_model: str = "phi4:latest"
    repair_model: str = "llama3.2:latest"

    # CPU inference only. The Metal path segfaults on macOS 13, and forcing
    # num_gpu=0 is the difference between this running and this crashing.
    num_gpu: int = 0
    temperature: float = 0.0
    request_timeout_s: float = 300.0

    # Stop conditions.
    max_rounds: int = 4
    patience: int = 2  # give up after this many rounds with no net improvement

    runs_dir: str = "runs"


settings = Settings()
