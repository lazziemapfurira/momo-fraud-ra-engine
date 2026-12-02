"""Central settings, read from environment variables or a .env file."""

from functools import lru_cache

from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", extra="ignore")

    postgres_user: str = "momo"
    postgres_password: str = "momo_dev_password"
    postgres_db: str = "momo"
    postgres_host: str = "localhost"
    postgres_port: int = 5433

    kafka_bootstrap: str = "localhost:19092"
    kafka_topic_transactions: str = "transactions"

    mlflow_tracking_uri: str = "sqlite:///mlflow.db"  # or http://localhost:5000 with Docker

    paysim_csv: str = "data/raw/paysim.csv"
    sample_frac: float = 0.1
    random_seed: int = 42

    @property
    def database_url(self) -> str:
        return (
            f"postgresql+psycopg2://{self.postgres_user}:{self.postgres_password}"
            f"@{self.postgres_host}:{self.postgres_port}/{self.postgres_db}"
        )


@lru_cache
def get_settings() -> Settings:
    return Settings()
