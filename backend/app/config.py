from functools import lru_cache
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        extra="ignore",
    )

    app_name: str = "商址智策 · SitePulse"
    app_version: str = "2.0.0"
    app_env: str = "development"
    cors_origins: str = "*"

    # Amap keys
    amap_web_key: str = ""
    amap_js_key: str = ""
    amap_security_proxy: str = "/_AMapService"
    amap_base_url: str = "https://restapi.amap.com"
    amap_timeout_seconds: float = 10.0
    amap_cache_ttl_seconds: int = 86400

    # OpenAI-compatible LLM
    llm_api_key: str = ""
    llm_base_url: str = "https://api.deepseek.com/v1"
    llm_model: str = "deepseek-chat"
    llm_timeout_seconds: float = 45.0

    # MySQL / TDSQL
    db_host: str = ""
    db_port: int = 29699
    db_user: str = "root"
    db_password: str = ""
    db_name: str = "amap_site_agent"

    @property
    def has_amap_web_key(self) -> bool:
        return bool(self.amap_web_key and self.amap_web_key.strip())

    @property
    def has_llm_key(self) -> bool:
        return bool(self.llm_api_key and self.llm_api_key.strip())

    @property
    def has_db_config(self) -> bool:
        return bool(self.db_host and self.db_host.strip() and self.db_name)


@lru_cache(maxsize=1)
def get_settings() -> Settings:
    return Settings()
