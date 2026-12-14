"""Pure presentation helpers shared by desktop UI and regression tests."""
def fit_geometry(screen, requested=None):
    x, y, width, height = screen
    max_width = max(320, width - 24)
    max_height = max(430, height - 24)
    if requested:
        rx, ry, rw, rh = requested
    else:
        rw, rh = 360, min(540, int(height * .76))
        rx, ry = x + width-rw-18, y+max(12, (height-rh)//2)
    rw = max(320, min(int(rw), max_width))
    rh = max(430, min(int(rh), max_height))
    rx = max(x+8, min(int(rx), x+width-rw-8))
    ry = max(y+8, min(int(ry), y+height-rh-8))
    return [rx, ry, rw, rh]


def normalize_models(value):
    result = []
    for model in value.get("models", value.get("data", [])):
        if not isinstance(model, dict) or model.get("visibility", "list") != "list":
            continue
        slug = model.get("slug") or model.get("id")
        if isinstance(slug, str) and slug:
            result.append({"slug": slug, "name": model.get("display_name") or slug})
    return result


def live_thread(thread):
    """Never let the example become the context of a real model request."""
    if not thread.get("demo"):
        return thread
    import uuid
    from .storage import now
    return {"id": str(uuid.uuid4()), "created": now(), "quote": thread.get("quote", ""),
            "source": thread.get("source", ""), "messages": [], "demo": False}
