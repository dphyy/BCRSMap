import os
from dataclasses import dataclass
from pathlib import Path

from dotenv import load_dotenv

ROOT = Path(__file__).resolve().parents[2]


@dataclass(frozen=True)
class Settings:
    token: str = ""
    email: str = ""
    password: str = ""
    feed_url: str = ""
    feed_token: str = ""
    machine_source: str = "feed"
    db_path: str = str(ROOT / "data/local/bcrsmap.sqlite")

    @classmethod
    def load(cls):
        load_dotenv(ROOT / ".env.local", override=False)
        return cls(
            token=os.getenv("ONEMAP_TOKEN", ""),
            email=os.getenv("ONEMAP_EMAIL", ""),
            password=os.getenv("ONEMAP_PASSWORD", ""),
            feed_url=os.getenv("BCRS_FEED_URL", ""),
            feed_token=os.getenv("BCRS_FEED_TOKEN", ""),
            machine_source=os.getenv("BCRS_SOURCE", "website"),
            db_path=os.getenv("BCRSMAP_DB", str(ROOT / "data/local/bcrsmap.sqlite")),
        )

    @property
    def routing_ready(self):
        return bool(self.token or (self.email and self.password))
