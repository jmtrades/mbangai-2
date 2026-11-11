"""Research providers. Each exposes available() -> (bool, reason) and search(keywords, countries, since_days) -> [AdRecord]."""
class ProviderError(Exception):
    def __init__(self, msg, kind="provider"):
        super().__init__(msg); self.kind = kind
