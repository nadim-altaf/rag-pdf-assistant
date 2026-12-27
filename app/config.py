from pathlib import Path
from typing import Literal

from pydantic import AnyHttpUrl, Field, SecretStr, model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=".env",
        env_ignore_empty=True,
        extra="ignore",
        str_strip_whitespace=True,
    )

    chroma_dir: Path = Path("chroma_db")
    embedding_model: str = Field(default="all-MiniLM-L6-v2", min_length=1)
    llm_provider: Literal["extractive", "ollama", "openai"] = "extractive"
    llm_base_url: AnyHttpUrl | None = None
    llm_model: str = ""
    llm_api_key: SecretStr | None = None
    max_upload_mb: int = Field(default=20, ge=1, le=100)
    max_pages: int = Field(default=300, ge=1, le=1000)
    min_similarity: float = Field(default=0.30, ge=0, le=1)

    @model_validator(mode="after")
    def check_provider(self) -> "Settings":
        if self.llm_provider != "extractive" and not self.llm_model:
            raise ValueError("Set LLM_MODEL for the selected provider.")
        if self.llm_provider == "openai" and not self.llm_base_url:
            raise ValueError("Set LLM_BASE_URL to the compatible API root.")
        return self
