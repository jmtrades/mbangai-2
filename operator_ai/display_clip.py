def clip(value, limit):
    text = str(value or "").strip()
    if len(text) <= limit:
        return text
    head = text[:limit - 1]
    return (head.rsplit(" ", 1)[0] if not text[limit - 1].isspace() else head).rstrip() + "…"
