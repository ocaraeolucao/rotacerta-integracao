from pydantic_settings import BaseSettings


class Settings(BaseSettings):
    portal_base_url: str = "https://rotacerta.solucoesterceirizadas.com.br/api/_"
    portal_login: str
    portal_password: str
    database_url: str
    sync_interval_seconds: int = 30
    request_delay_ms: int = 350

    class Config:
        env_file = ".env"
        extra = "ignore"


settings = Settings()
