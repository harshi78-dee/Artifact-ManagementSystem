"""Configuration settings for the application."""
from pydantic_settings import BaseSettings
from typing import Optional


class Settings(BaseSettings):
    """Application settings."""
    database_url: str = "sqlite:///./artifacts.db"
    storage_path: str = "./storage"
    secret_key: str = "dev-secret-key-change-in-production"
    webhook_url: Optional[str] = None
    retention_days: int = 90
    max_file_size: int = 10 * 1024 * 1024 * 1024  # 10GB
    multipart_chunk_size: int = 5 * 1024 * 1024  # 5MB
    
    class Config:
        env_file = ".env"
        case_sensitive = False


settings = Settings()


