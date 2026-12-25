from pydantic_settings import BaseSettings, SettingsConfigDict

class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", extra="ignore")
    database_url: str
    redis_url: str 
    jwt_secret: str 
    webhook_secret: str 
    enable_eval: bool = False

settings = Settings()