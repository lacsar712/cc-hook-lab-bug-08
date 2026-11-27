"""详情漏联查尝试读轨审计。"""
from __future__ import annotations

from app.services import join as core
from app.services import join_cutover as cutover
from app.services import join_dualwrite as dual


def audit_summary() -> dict:
    return {
        "title": "详情漏联查尝试审计",
        "core": core.dashboard(),
        "cutover": cutover.board(),
        "dualwrite": dual.dual_board(),
        "half": core.half_fix_display(),
    }
