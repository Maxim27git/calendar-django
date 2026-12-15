from pathlib import Path

from django.conf import settings

_CSS = Path(settings.BASE_DIR) / "core" / "static" / "core" / "css" / "style.css"


def static_version(request):
    """Версия статики для адреса CSS (?v=...): при изменении файла браузер
    гарантированно скачивает новую копию, а не берёт устаревшую из кеша."""
    try:
        version = int(_CSS.stat().st_mtime)
    except OSError:
        version = 0
    return {"STATIC_VERSION": version}
