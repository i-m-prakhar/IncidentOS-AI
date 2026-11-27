from functools import lru_cache
from pydantic_settings import BaseSettings, SettingsConfigDict

class Settings(BaseSettings):
    model_config: str = SettingsConfigDict(env_file=".env", extra="ignore")
    database_url: str = "sql:///./data/incidentos.sqlite3"
    demo_api_key: str = "local-dev-key"
    workflow_engine: str = "local"
    llm_provider: str = "rules"
    openai_api_key: str = ""
    openai_model: str = "gpt-5.4-mini"

@lru_cache
def get_settings():
    return Settings()