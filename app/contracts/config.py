"""可调参数（全部可被环境变量覆盖，测试直接注入）。"""

from __future__ import annotations

import dataclasses
import os


@dataclasses.dataclass(frozen=True)
class MapperConfig:
    # 对账参考日：到期提示「未来 N 天内到期」以它为基准，默认今天（UTC 日期）
    as_of_date: object = None
    due_soon_days: int = 90
    amount_scale_check: bool = True

    @classmethod
    def from_env(cls) -> "MapperConfig":
        return cls(due_soon_days=int(os.environ.get("DUE_SOON_DAYS", "90")))
