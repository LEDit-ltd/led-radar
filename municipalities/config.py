"""Settings. Everything the module writes lives outside the (public) Git repository."""
from __future__ import annotations

import os
from dataclasses import dataclass, field
from pathlib import Path

REPO = Path(__file__).resolve().parent.parent
FEEDS_DIR = REPO / "docs"  # read-only input: the published Radar feeds
LIVE_FEED_URL = "https://ledit-ltd.github.io/led-radar/"


def _default_dir() -> Path:
    base = os.environ.get("APPDATA") or str(Path.home() / ".local" / "share")
    return Path(base) / "LEDitRadar" / "municipalities"


@dataclass
class Config:
    data_dir: Path = field(default_factory=lambda: Path(os.environ.get("MUNICIPALITIES_DATA_DIR") or _default_dir()))
    database_url: str = field(default_factory=lambda: os.environ.get("MUNICIPALITIES_DATABASE_URL", ""))
    # Generic by default; set MUNICIPALITIES_USER_AGENT to add a contact address or company name.
    user_agent: str = field(default_factory=lambda: os.environ.get(
        "MUNICIPALITIES_USER_AGENT", "MunicipalContactsBot/1.0 (public institutional contacts; respects robots.txt)"))
    max_pages: int = 30
    max_pdfs: int = 5
    max_depth: int = 3
    delay: float = 2.0            # seconds between requests to the same host (a larger Crawl-delay wins)
    concurrency: int = 3          # municipalities at the same time
    connect_timeout: float = 10
    read_timeout: float = 30
    max_retries: int = 3
    max_html_bytes: int = 4_000_000
    max_pdf_bytes: int = 10_000_000
    max_pdf_pages: int = 15
    cache_days: int = 7
    stale_days: int = 180
    check_mx: bool = True

    def __post_init__(self):
        self.data_dir = Path(self.data_dir).resolve()
        if self.data_dir == REPO or REPO in self.data_dir.parents:
            raise ValueError(f"Data folder {self.data_dir} is inside the public repository; choose another one.")
        if not self.database_url:
            self.database_url = "sqlite:///" + (self.data_dir / "municipalities.sqlite").as_posix()
        elif self.database_url.startswith("sqlite:///"):
            db = Path(self.database_url[len("sqlite:///"):]).resolve()
            if REPO in db.parents:
                raise ValueError("The SQLite database must not be inside the public repository.")
        self.delay = max(self.delay, 2.0)
        self.concurrency = min(max(self.concurrency, 1), 3)

    @property
    def cache_dir(self) -> Path:
        return self.data_dir / "cache"

    @property
    def export_dir(self) -> Path:
        return self.data_dir / "exports"

    @property
    def log_dir(self) -> Path:
        return self.data_dir / "logs"

    def ensure_dirs(self) -> None:
        for d in (self.data_dir, self.cache_dir, self.export_dir, self.log_dir):
            d.mkdir(parents=True, exist_ok=True)
