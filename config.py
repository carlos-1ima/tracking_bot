import os
from dataclasses import dataclass
from dotenv import load_dotenv
 
@dataclass
class Config:
    telegram_token: str
    track17_api_key: str        
    seurastreio_api_key: str   
    db_path: str
    check_interval_minutes: int
 
    @classmethod
    def load(cls) -> "Config":
        load_dotenv()
 
        token = os.getenv("TELEGRAM_TOKEN")
        if not token:
            raise ValueError(
                "❌ TELEGRAM_TOKEN não encontrado!\n"
                "Crie um arquivo .env com TELEGRAM_TOKEN=seu_token"
            )
 
        return cls(
            telegram_token=token,
            track17_api_key=os.getenv("TRACK17_API_KEY", ""),
            seurastreio_api_key=os.getenv("SEURASTREIO_API_KEY", ""),
            db_path=os.getenv("DB_PATH", "tracking.db"),
            check_interval_minutes=int(os.getenv("CHECK_INTERVAL_MINUTES", "30")),
        )