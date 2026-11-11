"""AdRecord: one ad, whichever provider found it (Appendix F5.2)."""
import time
from dataclasses import dataclass, field, asdict


@dataclass
class AdRecord:
    provider: str
    library_id: str = ""
    page_id: str = ""
    advertiser: str = ""
    body: str = ""
    link_url: str = ""          # landing URL or display domain (the Meta API gives the display caption, not the full URL)
    headline: str = ""
    cta: str = ""
    started: float | None = None
    stopped: float | None = None
    active: bool = False
    countries: list = field(default_factory=list)
    creatives_count: int = 1
    snapshot_url: str = ""
    fetched_at: float = field(default_factory=time.time)

    def days_active(self, now=None):
        if not self.started: return 0
        end = self.stopped if (self.stopped and not self.active) else (now or time.time())
        return max(0, int((end - self.started) // 86400))

    def to_dict(self): return asdict(self)
