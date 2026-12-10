"""金额清洗器单元测试：整数分、边界值、拒绝规则。"""

import pytest

from app.contracts.amounts import (
    AmbiguousDecimalError,
    AmountParseError,
    EmptyAmountError,
    OutOfRangeAmountError,
    parse_amount_to_fen,
)
from app.contracts.money import MAX_AMOUNT_FEN, fen_to_decimal, fen_to_yuan_text, yuan_decimal_to_fen
from decimal import Decimal


@pytest.mark.parametrize(
    "raw,fen",
    [
        ("24000.00", 2400000),
        ("\u00a524,000.00", 2400000),          # 半角 ¥
        ("\uffe524000", 2400000),             # 全角 ￥
        ("¥" + "8,800.00", 880000),      # 货币符号 + 千分位
        ("８８００．００", 880000),               # 全角数字与小数点
        ("9,999.99元", 999999),
        ("RMB 1,234.5", 123450),
        ("(1,000.00)", -100000),              # 括号负
        ("-1000", -100000),
        ("1000-", -100000),
        ("0", 0),
        ("24000.0", 2400000),
        (24000, 2400000),                      # 整数按元解释
        ("24000.05", 2400005),                 # 两位小数不丢分
    ],
)
def test_parse_ok(raw, fen):
    assert parse_amount_to_fen(raw) == fen
    assert isinstance(parse_amount_to_fen(raw), int)


@pytest.mark.parametrize(
    "raw,exc",
    [
        ("", EmptyAmountError),
        ("   ", EmptyAmountError),
        (None, EmptyAmountError),
        ("24000.005", AmbiguousDecimalError),   # 拒绝四舍五入
        ("1.234", AmbiguousDecimalError),
        ("abc", AmountParseError),
        ("1,23.00", AmountParseError),          # 千分位位置非法
        (True, AmountParseError),
        (str(MAX_AMOUNT_FEN), OutOfRangeAmountError),  # 10**13 分 = 10 亿元，超出上限
    ],
)
def test_parse_rejected(raw, exc):
    with pytest.raises(exc):
        parse_amount_to_fen(raw)


def test_error_codes_are_stable():
    # 失败长相：错误码就是报告里 unparsed_amount.raw 旁边那个 code，供 AC 判据 grep
    with pytest.raises(AmbiguousDecimalError) as e:
        parse_amount_to_fen("1.005")
    assert e.value.code == "AMOUNT_TOO_MANY_DECIMALS"
    assert "AMOUNT_TOO_MANY_DECIMALS" in str(e.value)


def test_fen_to_yuan_text_edges():
    assert fen_to_yuan_text(0) == "0.00"
    assert fen_to_yuan_text(5) == "0.05"
    assert fen_to_yuan_text(24430050) == "244,300.50"
    assert fen_to_yuan_text(-1) == "-0.01"
    assert fen_to_yuan_text(MAX_AMOUNT_FEN) == "100,000,000,000.00"
    with pytest.raises(TypeError):
        fen_to_yuan_text(1.5)          # 浮点一律拒绝，防止有人把 float 混进来
    with pytest.raises(TypeError):
        fen_to_yuan_text(True)


@pytest.mark.parametrize("fen", [0, 1, 99, 100, 880000, 24430050, -24430050, 99999999])
def test_decimal_roundtrip_matches_integer_conversion(fen):
    d = fen_to_decimal(fen)
    assert yuan_decimal_to_fen(d) == fen
    assert str(d) == fen_to_yuan_text(fen).replace(",", "")


def test_money_never_uses_float():
    # 0.1 + 0.2 这类浮点误差在整数分世界里根本不存在
    total = sum(parse_amount_to_fen(x) for x in ("0.10", "0.20"))
    assert fen_to_yuan_text(total) == "0.30"