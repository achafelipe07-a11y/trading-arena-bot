"""Carrega configuração a partir do .env"""
import os
from dotenv import load_dotenv

load_dotenv()


def _ids(raw: str):
    return {int(x.strip()) for x in raw.split(",") if x.strip()}


# Telegram
BOT_TOKEN = os.getenv("BOT_TOKEN", "")
ADMIN_CHAT_ID = int(os.getenv("ADMIN_CHAT_ID") or 0)
ADMIN_USER_IDS = _ids(os.getenv("ADMIN_USER_IDS", ""))
GROUP_INVITE_LINK = os.getenv("GROUP_INVITE_LINK", "")
PUBLIC_CHANNEL = os.getenv("PUBLIC_CHANNEL", "@TradingArenaOficial")

# MEXC
MEXC_REFERRAL_LINK = os.getenv("MEXC_REFERRAL_LINK", "")
MEXC_REFERRAL_CODE = os.getenv("MEXC_REFERRAL_CODE", "")
MEXC_API_KEY = os.getenv("MEXC_API_KEY", "")
MEXC_API_SECRET = os.getenv("MEXC_API_SECRET", "")
MEXC_AUTO_SYNC = os.getenv("MEXC_AUTO_SYNC", "false").lower() == "true"

# Competição
EDITION_NAME = os.getenv("EDITION_NAME", "Trading Arena #1")
START_DATE = os.getenv("START_DATE", "")
END_DATE = os.getenv("END_DATE", "")
MIN_CAPITAL_USDT = float(os.getenv("MIN_CAPITAL_USDT") or 50)
RANKING_METRIC = os.getenv("RANKING_METRIC", "pnl_pct")
MIN_VOLUME_USDT = float(os.getenv("MIN_VOLUME_USDT") or 0)

PRIZES = {1: "R$ 5.000", 2: "R$ 3.000", 3: "R$ 2.000"}


def is_admin(user_id: int) -> bool:
    return user_id in ADMIN_USER_IDS
