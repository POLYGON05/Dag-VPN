"""Проверка TRC20 USDT-транзакций по данным TronScan (чистые функции, без сети).

Отдельный модуль, чтобы парсинг можно было тестировать офлайн
(bot/test_troncheck.py) без токена бота и без доступа к TronScan.
"""

TRONSCAN_TX_URL = "https://apilist.tronscanapi.com/api/transaction-info?hash={hash}"


def parse_tronscan_tx(data):
    """Из JSON-ответа TronScan /api/transaction-info достаёт
    {"to_address", "symbol", "amount"} или None, если транзакция
    не подтверждена или данные не похожи на TRC20-перевод."""
    if not isinstance(data, dict) or not data.get("confirmed"):
        return None
    cd = data.get("contractData") or {}
    to_address = (cd.get("to_address") or "").lower()
    token_info = cd.get("tokenInfo") or {}
    symbol = (token_info.get("tokenAbbr") or "").upper()
    raw = cd.get("amount_str") or cd.get("amount")
    if raw is None:
        return None
    try:
        decimals = int(token_info.get("tokenDecimal", 6))  # USDT TRC20 = 6
        amount = int(str(raw).split(".")[0]) / (10 ** decimals)
    except (TypeError, ValueError, ZeroDivisionError):
        return None
    if not to_address or not symbol:
        return None
    return {"to_address": to_address, "symbol": symbol, "amount": amount}


def trc20_ok(data, expected_address, expected_amount, tolerance=0.02):
    """Проверка перевода: (ok, причина, фактическая сумма).
    tolerance — допустимое отклонение суммы вниз (2% по умолчанию)."""
    parsed = parse_tronscan_tx(data)
    if parsed is None:
        return False, "транзакция не найдена или не подтверждена", 0.0
    if parsed["symbol"] != "USDT":
        return False, f"токен {parsed['symbol']}, а не USDT", parsed["amount"]
    if parsed["to_address"] != expected_address.lower():
        return False, "адрес получателя не совпадает", parsed["amount"]
    if parsed["amount"] < expected_amount * (1 - tolerance):
        return (
            False,
            f"сумма {parsed['amount']} меньше ожидаемой {expected_amount}",
            parsed["amount"],
        )
    return True, "ok", parsed["amount"]


async def fetch_tx(txid, timeout=20.0):
    """GET TronScan и возврат JSON. httpx импортируется лениво,
    чтобы модуль можно было тестировать офлайн без httpx."""
    import httpx

    async with httpx.AsyncClient(timeout=timeout) as client:
        resp = await client.get(TRONSCAN_TX_URL.format(hash=txid))
        resp.raise_for_status()
        return resp.json()
