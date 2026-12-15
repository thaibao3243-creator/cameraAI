from pydantic_settings import BaseSettings, SettingsConfigDict

class Settings(BaseSettings):
    REDIS_URL: str = "redis://localhost:6379"
    GOOGLE_API_KEY: str = ""
    OPENROUTER_API_KEY: str = ""
    GROQ_API_KEY: str = ""
    SUPABASE_URL: str = "https://krjyyrxmbhmpmmgtgfhz.supabase.co"
    SUPABASE_KEY: str = ""
    ENVIRONMENT: str = "dev"
    BASE_URL: str = "http://localhost:8000"
    SEPAY_API_KEY: str = ""
    SEPAY_BANK_CODE: str = "MB"
    SEPAY_ACCOUNT_NUMBER: str = ""
    SEPAY_ACCOUNT_NAME: str = ""

    model_config = SettingsConfigDict(
        env_file="E:/CameraAI/.env",
        extra="ignore"
    )

settings = Settings()
