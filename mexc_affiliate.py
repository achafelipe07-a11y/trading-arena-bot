"""
Cliente da API de AFILIADO da MEXC.

IMPORTANTE: usa A SUA credencial de afiliado (MEXC_API_KEY/SECRET), gerada na sua
própria conta com permissão SOMENTE LEITURA. NUNCA recebe nem armazena a chave de
nenhum participante. O participante só informa o UID público dele.

Assinatura (padrão spot v3 da MEXC):
  - cada request assinado leva 'timestamp' (ms) e 'signature' na query
  - signature = HMAC_SHA256(secret, query_string)
  - header: X-MEXC-APIKEY: <api_key>

Os endpoints de afiliado ("Get Affiliate Referral Data" / "Get Subaffiliates Data")
existem na API spot v3. O caminho/parametros exatos podem variar conforme o nível de
acesso liberado pra sua conta de afiliado — CONFIRME no painel/doc do seu gerente MEXC
e ajuste AFFILIATE_REFERRAL_PATH / os nomes dos campos abaixo. Toda a lógica do bot
funciona em modo MANUAL enquanto AUTO_SYNC=false; quando confirmar, é só ligar.
Doc base: https://mexcdevelop.github.io/apidocs/spot_v3_en/
"""
import hashlib
import hmac
import time
from urllib.parse import urlencode

import httpx

import config

BASE_URL = "https://api.mexc.com"

# >>> CONFIRMAR caminho exato com seu gerente/doc de afiliado MEXC <<<
AFFILIATE_REFERRAL_PATH = "/api/v3/affiliate/referral"
AFFILIATE_FUTURES_PATH = "/api/v3/affiliate/referral/futures"


class MexcNotConfigured(Exception):
    """API de afiliado não configurada — bot deve cair no modo manual."""


def _ready() -> bool:
    return bool(config.MEXC_AUTO_SYNC and config.MEXC_API_KEY and config.MEXC_API_SECRET)


def _sign(params: dict) -> dict:
    params = dict(params)
    params["timestamp"] = int(time.time() * 1000)
    params["recvWindow"] = 5000
    query = urlencode(params)
    sig = hmac.new(
        config.MEXC_API_SECRET.encode(),
        query.encode(),
        hashlib.sha256,
    ).hexdigest()
    params["signature"] = sig
    return params


def _get(path: str, params: dict) -> dict:
    if not _ready():
        raise MexcNotConfigured()
    headers = {"X-MEXC-APIKEY": config.MEXC_API_KEY}
    signed = _sign(params)
    with httpx.Client(timeout=15) as client:
        r = client.get(BASE_URL + path, params=signed, headers=headers)
        r.raise_for_status()
        return r.json()


# ----------------------------------------------------------------------------
# Funções de alto nível usadas pelo bot. Ajuste o parsing conforme a resposta
# real da sua API de afiliado (os nomes de campo abaixo são um palpite razoável).
# ----------------------------------------------------------------------------

def verify_uid_is_referral(uid: str) -> bool:
    """True se o UID está na SUA rede de indicação (criado pelo seu link)."""
    data = _get(AFFILIATE_REFERRAL_PATH, {"uid": str(uid)})
    rows = data.get("data") or data.get("list") or []
    return any(str(r.get("uid") or r.get("inviteeUid")) == str(uid) for r in rows)


def get_referee_metrics(uid: str) -> dict:
    """
    Retorna {'equity': float, 'volume': float} do indicado, no período da edição.
    'volume' = volume de futuros acumulado; 'equity' = patrimônio atual da conta.
    Ajuste as chaves conforme a resposta real.
    """
    data = _get(
        AFFILIATE_FUTURES_PATH,
        {"uid": str(uid), "startTime": _edition_start_ms(), "endTime": int(time.time() * 1000)},
    )
    d = (data.get("data") or {})
    return {
        "equity": float(d.get("equity") or d.get("balance") or 0),
        "volume": float(d.get("volume") or d.get("turnover") or 0),
    }


def _edition_start_ms() -> int:
    from datetime import datetime, timezone
    if not config.START_DATE:
        return 0
    dt = datetime.strptime(config.START_DATE, "%Y-%m-%d").replace(tzinfo=timezone.utc)
    return int(dt.timestamp() * 1000)


def auto_sync_enabled() -> bool:
    return _ready()
