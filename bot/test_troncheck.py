"""Офлайн-тесты парсинга TronScan (запуск: python test_troncheck.py).

Проверяют чистые функции из troncheck.py без сети и без токена бота.
"""
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from troncheck import parse_tronscan_tx, trc20_ok

ADDR = "TX5FqNh6sZRhbS3SVJ9mHq9B3nwQ4y1K2a"  # тестовый адрес получателя


def tx(confirmed=True, to=ADDR, abbr="USDT", decimals=6, amount="3500000", amount_str=None):
    d = {
        "id": "testhash",
        "confirmed": confirmed,
        "contractType": 31,
        "contractData": {
            "to_address": to,
            "tokenInfo": {"tokenAbbr": abbr, "tokenDecimal": decimals},
        },
    }
    if amount_str is not None:
        d["contractData"]["amount_str"] = amount_str
    else:
        d["contractData"]["amount"] = amount
    return d


def check(name, cond):
    if not cond:
        raise AssertionError(f"FAIL: {name}")
    print(f"ok: {name}")


# 1. Счастливый путь: подтверждённый USDT-перевод 3.5 на наш адрес
ok, reason, amount = trc20_ok(tx(), ADDR, 3.5)
check("happy path ok=True", ok)
check("happy path amount=3.5", abs(amount - 3.5) < 1e-9)

# 2. Неподтверждённая
ok, reason, _ = trc20_ok(tx(confirmed=False), ADDR, 3.5)
check("unconfirmed rejected", not ok)

# 3. Чужой адрес получателя
ok, reason, _ = trc20_ok(tx(to="TXdifferent123"), ADDR, 3.5)
check("wrong address rejected", not ok and "адрес" in reason)

# 4. Не USDT (нативный TRX-перевод без tokenInfo)
ok, reason, _ = trc20_ok(
    {"confirmed": True, "contractData": {"to_address": ADDR, "amount": 3500000}}, ADDR, 3.5
)
check("non-USDT rejected", not ok)

# 5. Сумма меньше ожидаемой (3.0 < 3.5 * 0.98)
ok, reason, _ = trc20_ok(tx(amount="3000000"), ADDR, 3.5)
check("low amount rejected", not ok)

# 6. Сумма в пределах допуска (3.45 >= 3.43) — принимаем
ok, reason, _ = trc20_ok(tx(amount="3450000"), ADDR, 3.5)
check("amount within 2% tolerance accepted", ok)

# 7. amount как строка через amount_str
ok, reason, amount = trc20_ok(tx(amount=None, amount_str="3500000"), ADDR, 3.5)
check("amount_str path works", ok and abs(amount - 3.5) < 1e-9)

# 8. Мусор на входе
check("garbage input rejected", parse_tronscan_tx({"foo": 1}) is None)
check("none input rejected", parse_tronscan_tx(None) is None)

print("\nALL TESTS PASSED")
