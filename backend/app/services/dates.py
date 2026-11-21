from datetime import date, datetime
from zoneinfo import ZoneInfo

from app.config import get_settings


def today() -> date:
    """Date du jour dans le fuseau de l'application (pas celui du serveur)."""
    return datetime.now(ZoneInfo(get_settings().app_timezone)).date()
