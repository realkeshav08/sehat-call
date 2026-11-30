from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", extra="ignore")

    database_url: str = "postgresql://sehat:sehat@localhost:5433/sehat_call"
    cors_origins: str = "http://localhost:3000,http://127.0.0.1:3000"
    soft_hold_seconds: int = 300
    mean_consult_minutes: int = 12
    gemini_api_key: str = ""
    gemini_models: str = "gemini-2.5-flash-lite,gemini-2.5-flash,gemini-3-flash-preview"
    sarvam_api_key: str = ""

    # Fallback chain — browser always last safety net
    telephony_chain: str = "exotel,browser"
    public_base_url: str = "http://localhost:8000"

    # Exotel
    exotel_api_key: str = ""
    exotel_api_token: str = ""
    exotel_sid: str = ""
    exotel_virtual_number: str = ""
    exotel_subdomain: str = "api.exotel.com"
    exotel_stream_token: str = ""
    # Call flow (App Bazaar app id) used for the outbound token callback.
    exotel_app_id: str = ""

    @property
    def origins(self) -> list[str]:
        return [o.strip() for o in self.cors_origins.split(",") if o.strip()]


settings = Settings()
