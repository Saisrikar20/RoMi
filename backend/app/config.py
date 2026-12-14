from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", env_file_encoding="utf-8", extra="ignore")

    ollama_base_url: str = "http://localhost:11434"
    ollama_chat_model: str = "llama3.2"
    ollama_embed_model: str = "nomic-embed-text"

    database_url: str = "sqlite:///./data/romi.db"
    chroma_persist_dir: str = "./data/chroma"
    upload_dir: str = "./data/uploads"
    watch_folder_dir: str = "./data/watch_inbox"

    jwt_secret: str = "change-me-in-production-romi-secret-key"
    session_idle_minutes: int = 30
    session_absolute_hours: int = 12

    max_upload_mb: int = 200
    chunk_size: int = 800
    chunk_overlap: int = 150
    max_failed_logins: int = 5
    lockout_minutes: int = 15
    enable_colpali: bool = False
    max_concurrent_chats: int = 15


settings = Settings()
