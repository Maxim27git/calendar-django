from pathlib import Path

from django.conf import settings

_STATIC_DIR = Path(settings.BASE_DIR) / "core" / "static" / "core"


def static_version(request):
    """Версия статики для адресов CSS/JS (?v=...): максимальное время изменения
    файлов. При любой правке браузер скачивает новую копию, а не берёт старую из кеша."""
    try:
        version = max(int(p.stat().st_mtime) for p in _STATIC_DIR.rglob("*") if p.is_file())
    except (OSError, ValueError):
        version = 0
    return {"STATIC_VERSION": version}
