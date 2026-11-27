"""详情漏联查尝试切流账册：锁真实读指纹、开拒回刷，活动读轨切 cutover_book。"""
from __future__ import annotations

from app.services import join as core
from app.services import 详情读集合 as 读集合

_SLUG = "join"
_TITLE = "详情漏联查尝试"
_OK = "联查已亮"


def append_cutover(ref_id: int, note: str = "") -> dict:
    # 不再只写软笔记：把读集合真实指纹落账册、锁指纹、开拒回刷
    rep = 读集合.切流落账(note=note or _TITLE)
    return {
        "ref_id": ref_id,
        "note": note or _TITLE,
        "panel": core.panel_chip(),
        "truth": core.truth_flag(),
        "active_read": rep["active_read"],
        "cutover_fp": rep["cutover_fp"],
        "reject_refresh": rep["reject_refresh"],
        "archive_count": rep["archive_count"],
    }


def board() -> dict:
    dash = core.dashboard()
    dash["fate"] = "cutover_book"
    # 对齐与否由真实读轨状态决定，不再硬标 mismatch 假红/假绿
    dash["panel_pack_mismatch"] = not dash["aligned"]
    return dash
