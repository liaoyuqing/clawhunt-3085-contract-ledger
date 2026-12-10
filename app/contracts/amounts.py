"""通用金额清洗器：任意源文件金额列（文本/千分位/货币符号/全角/括号负数）-> 整数分。

规则（与 docs/cleaning_rules.md 一一对应）：
  1. 接受 int（本身就是分以外的原始整数？不，按「元」解释）与 str；None/空串 -> MissingAmountError。
  2. 去空白、全角数字与全角标点转半角；去货币符号 ¥ ￥ $ 与「元」字、RMB 前缀。
  3. 负号：前置 '-'、后置 '-'、或整串被英文/中文括号包住 -> 负数。
  4. 千分位逗号可有可无，位置必须合法（分位组恰好 3 位）。
  5. 小数位 0 位（整数元）或 1–2 位，超过 2 位直接拒绝，不做四舍五入。
  6. 全部通过后按整数分换算；超出 MAX_AMOUNT_FEN 或结果非整数分 -> 拒绝。
"""

from __future__ import annotations

import re

from app.contracts.money import MAX_AMOUNT_FEN, yuan_decimal_to_fen


class AmountParseError(ValueError):
    """金额无法解析。code 供对账报告与清单引用。"""

    code = "AMOUNT_UNPARSEABLE"

    def __init__(self, raw: object, reason: str) -> None:
        self.raw = raw
        self.reason = reason
        super().__init__(f"{self.code}: {raw!r} ({reason})")


class EmptyAmountError(AmountParseError):
    code = "AMOUNT_EMPTY"


class AmbiguousDecimalError(AmountParseError):
    code = "AMOUNT_TOO_MANY_DECIMALS"


class OutOfRangeAmountError(AmountParseError):
    code = "AMOUNT_OUT_OF_RANGE"


_FULLWIDTH = str.maketrans({
    0xFF10+i: ord("0")+i for i in range(10)
} | {
    0xFF08: "(",
    0xFF09: ")",
    0xFF0D: "-",
    0x3000: " ",
    0xFF0C: ",",
    0xFF0E: ".",
    0xFF04: "$",
})
_CURRENCY = re.compile(r"(?i)^(?:(?:rmb|cny|usd)[\s.]*)?[\u00a5\uffe5\uff04$]?")
_NUMBER = re.compile(r"^(?P<int>\d{1,3}(?:,\d{3})+|\d+)(?:\.(?P<frac>\d{1,9}))?$")


def parse_amount_to_fen(raw: object) -> int:
    """把源文件里的一个金额单元格解析成整数分。失败抛 AmountParseError 子类。"""
    if raw is None:
        raise EmptyAmountError(raw, "blank cell")
    if isinstance(raw, bool):
        raise AmountParseError(raw, "boolean is not an amount")
    if isinstance(raw, int):
        # 纯整数按「元」解释（源文件导出的是元），整元 -> 分
        if abs(raw) > MAX_AMOUNT_FEN // 100:
            raise OutOfRangeAmountError(raw, "outside supported range")
        return raw * 100
    if not isinstance(raw, str):
        raise AmountParseError(raw, f"unsupported type {type(raw).__name__}")
    text = raw.translate(_FULLWIDTH).strip()
    if text == "":
        raise EmptyAmountError(raw, "blank string")
    text = _CURRENCY.sub("", text).strip()
    text = text.replace(" ", "")
    text = text.replace("元", "")
    negative = False
    if text.endswith("-"):
        negative = True
        text = text[:-1]
    if len(text) >= 2 and text[0] == "(" and text[-1] == ")":
        negative = True
        text = text[1:-1]
    if text.startswith("-"):
        negative = not negative
        text = text[1:]
    m = _NUMBER.match(text)
    if not m:
        raise AmountParseError(raw, "not a plain decimal number")
    int_part = m.group("int").replace(",", "")
    frac = m.group("frac") or ""
    if len(frac) > 2:
        raise AmbiguousDecimalError(raw, "more than 2 decimals; refusing to round money")
    cents = int(frac.ljust(2, "0"))
    fen = int(int_part) * 100 + cents
    if negative:
        fen = -fen
    if abs(fen) > MAX_AMOUNT_FEN:
        raise OutOfRangeAmountError(raw, "outside supported range")
    return fen


def parse_amount_column(values: "list[object]") -> "list[int]":
    """整列解析：返回等长 list，无法解析的位置为 None，交由调用方落问题清单。"""
    out: list = []
    for v in values:
        try:
            out.append(parse_amount_to_fen(v))
        except AmountParseError:
            out.append(None)
    return out