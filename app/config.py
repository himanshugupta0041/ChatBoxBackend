from functools import lru_cache
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", env_file_encoding="utf-8", extra="ignore")

    app_name: str = "Visiting Card Agent"
    debug: bool = True
    api_prefix: str = "/api"

    mongodb_uri: str = "mongodb://localhost:27017"
    mongodb_db: str = "visiting_card_agent"

    openai_api_key: str = ""
    openai_model: str = "gpt-4o-mini"

    google_sheets_spreadsheet_id: str = ""
    google_service_account_json: str = ""
    google_service_account_file: str = ""

    whatsapp_api_token: str = ""
    whatsapp_phone_number_id: str = ""
    whatsapp_notify_to: str = ""

    upload_dir: str = "uploads"
    base_url: str = ""

    cors_origins: str = "http://localhost:5173,http://localhost:3000,https://chat-box-backend-pearl.vercel.app/"


@lru_cache
def get_settings() -> Settings:
    return Settings()
