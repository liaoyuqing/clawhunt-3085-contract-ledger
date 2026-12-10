# 金额清洗规则（app/contracts/amounts.py）

金额一律落到 **整数分**，全程不出现 float。parse_amount_to_fen(raw) -> int。

| # | 规则 | 示例 |
|---|------|------|
| 1 | 先做 NFKC 归一：全角数字/标点/空格转半角 | ８８００．００ -> 8800.00 |
| 2 | 去货币符号与「元」字，RMB/CNY/USD 前缀连同其后空格一起去掉 | ¥8,800.00 / ￥24000 / RMB 1,234.5 / 9,999.99元 |
| 3 | 负数三种写法：前置 -、后置 -、整串被 ()/（）包住 | -1000 / 1000- / (1,000.00) |
| 4 | 千分位逗号可有可无，但分位必须恰好 3 位 | 1,234,567.89 通过；1,23.00 拒绝 |
| 5 | 小数位 0–2 位；超过 2 位直接拒绝，**绝不四舍五入** | 24000.005 -> AMOUNT_TOO_MANY_DECIMALS |
| 6 | 整数按「元」解释 | 24000 -> 2400000 分 |
| 7 | 空单元格/空串 -> AMOUNT_EMPTY；非数字 -> AMOUNT_UNPARSEABLE；超出 10^13 分 -> AMOUNT_OUT_OF_RANGE | |

保留两位小数时用 cents = int(frac.ljust(2, "0"))，金额 = int(int_part) * 100 + cents，纯整数运算。

## 展示方向
- fen_to_yuan_text(fen) -> "244,300.50"（divmod，带千分位，负数带 -）。
- fen_to_yuan_str(fen) -> "244300.50"（不带千分位），xlsx 单元格写它，openpyxl 存成精确小数而不是二进制浮点。
- fen_to_decimal(fen) -> Decimal，只用于需要 Decimal 的比较/断言。