"""金额工具：一律整数分，展示时才走整数算术换算成「元.角分」，全程不经过浮点。"""

from __future__ import annotations

from decimal import Decimal

MAX_AMOUNT_FEN = 10**13  # 十亿元级上限，超出视为脏数据


def fen_to_yuan_text(fen: int) -> str:
    """整数分 -> 两位小数元的字符串，纯整数算术（divmod），不做四舍五入、不经浮点。"""
    if not isinstance(fen, int) or isinstance(fen, bool):
        raise TypeError(f"amount_fen must be int, got {type(fen).__name__}")
    sign = "-" if fen < 0 else ""
    whole, cents = divmod(abs(fen), 100)
    return f"{sign}{whole:,}.{cents:02d}"


def fen_to_decimal(fen: int) -> Decimal:
    """整数分 -> Decimal 元（精确，两位小数），给 openpyxl 写数值单元格用。"""
    if not isinstance(fen, int) or isinstance(fen, bool):
        raise TypeError(f"amount_fen must be int, got {type(fen).__name__}")
    return (Decimal(fen) / Decimal(100)).quantize(Decimal("0.01"))


def fen_to_yuan_str(fen: int) -> str:
    """整数分 -> 两位小数元字符串（无千分位），写入 xlsx 时用，保证 0.01 之类金额不经过二进制浮点。"""
    if not isinstance(fen, int) or isinstance(fen, bool):
        raise TypeError(f"amount_fen must be int, got {type(fen).__name__}")
    sign = "-" if fen < 0 else ""
    whole, cents = divmod(abs(fen), 100)
    return f"{sign}{whole}.{cents:02d}"


def yuan_decimal_to_fen(value: Decimal) -> int:
    """Decimal 元 -> 整数分；非两位小数以内可直接表示的金额拒绝（避免静默截断）。"""
    q = value.quantize(Decimal("0.01"))
    if q != value:
        raise ValueError(f"amount {value} has more than 2 decimal places")
    return int(q * 100)