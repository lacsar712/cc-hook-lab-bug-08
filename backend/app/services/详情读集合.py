"""详情读集合：详情补联尝试表的旁路只读读集合（cutover_book 轨）。

形态：尝试集合收进旁路凭证（读轨指纹），空壳拒回刷成零次。
- 读：单事务内联 事件/投递尝试/死信，返回带读轨凭证的读集合；零是联查结果，不是漏联影子。
- 切流：把真实读指纹落进只读切流账册，活动读轨切到 cutover_book，并开启拒回刷。
- 回刷：空壳（次数与读集合实账不符）一律拒绝，已有尝试不得被刷成零。
"""
from __future__ import annotations
import hashlib

from app.db import 连接
from app.services import join as core
from app.services.时间 import 此刻

_SLUG = core._SLUG
_CUTOVER = core._CUTOVER


def _指纹(尝试行: list[dict]) -> str:
    料 = "|".join(
        f"{r['尝试号']}:{r['状态']}:{r['响应码']}:{r['投递时']}" for r in 尝试行
    )
    return "fp-" + hashlib.sha256(料.encode("utf-8")).hexdigest()[:24]


def _读(conn, 事件号: str) -> dict | None:
    ev = conn.execute("SELECT * FROM 事件 WHERE 事件号=?", (事件号,)).fetchone()
    if not ev:
        return None
    尝试行 = [
        dict(r)
        for r in conn.execute(
            "SELECT * FROM 投递尝试 WHERE 事件号=? ORDER BY 投递时 ASC, 尝试号 ASC",
            (事件号,),
        ).fetchall()
    ]
    dl = conn.execute("SELECT * FROM 死信 WHERE 事件号=?", (事件号,)).fetchone()
    d = dict(ev)
    d["尝试次数"] = len(尝试行)
    d["尝试"] = 尝试行
    d["死信"] = dict(dl) if dl else None
    fp = _指纹(尝试行)
    d["读来源"] = "读集合"
    d["读轨凭证"] = {
        "读轨": core.active_read_ref(),
        "指纹": fp,
        "尝试数": len(尝试行),
        "时刻": 此刻(),
    }
    return d


def 读事件详情(事件号: str) -> dict | None:
    """旁路读集合：单事务联查尝试表，返回带凭证的详情。"""
    conn = 连接()
    try:
        return _读(conn, 事件号)
    finally:
        conn.close()


def 读指纹(事件号: str) -> str:
    conn = 连接()
    try:
        行 = conn.execute(
            "SELECT * FROM 投递尝试 WHERE 事件号=? ORDER BY 投递时 ASC, 尝试号 ASC",
            (事件号,),
        ).fetchall()
        return _指纹([dict(r) for r in 行])
    finally:
        conn.close()


def 切流账册状态() -> dict:
    conn = 连接()
    try:
        return {
            "active_read": core._get(conn, f"{_SLUG}_active_read", core._OLD),
            "reject_refresh": core._get(conn, f"{_SLUG}_reject_refresh", "0") == "1",
            "cutover_fp": core._get(conn, f"{_SLUG}_cutover_fp", ""),
        }
    finally:
        conn.close()


def 切流落账(note: str = "") -> dict:
    """落切流：真实读指纹入只读账册，活动读轨切 cutover_book，开拒回刷。"""
    conn = 连接()
    try:
        core._ensure(conn)
        行 = conn.execute(
            "SELECT 事件号 FROM 事件 ORDER BY 入队时 ASC"
        ).fetchall()
        账 = {}
        for r in 行:
            eid = r["事件号"]
            tries = [
                dict(x)
                for x in conn.execute(
                    "SELECT * FROM 投递尝试 WHERE 事件号=? ORDER BY 投递时 ASC, 尝试号 ASC",
                    (eid,),
                ).fetchall()
            ]
            fp = _指纹(tries)
            账[eid] = fp
            # 只读归档：每事件一份读指纹，空壳回刷以此对账
            core._set(conn, f"{_SLUG}_archive_{eid}", fp)
        总账 = hashlib.sha256(
            "|".join(f"{k}={v}" for k, v in sorted(账.items())).encode("utf-8")
        ).hexdigest()[:24]
        账册指纹 = "fp-book-" + 总账
        core._set(conn, f"{_SLUG}_cutover_fp", 账册指纹)
        core._set(conn, f"{_SLUG}_active_read", _CUTOVER)
        core._set(conn, f"{_SLUG}_reject_refresh", "1")
        core._set(conn, f"{_SLUG}_truth", core._OK)
        core._set(conn, f"{_SLUG}_panel_chip", core._OK)
        core._set(conn, f"{_SLUG}_cutover_note", note or "详情补联尝试表")
        conn.commit()
    finally:
        conn.close()
    return {
        "active_read": _CUTOVER,
        "reject_refresh": True,
        "cutover_fp": 切流账册状态()["cutover_fp"],
        "archive_count": len(core.archive_rows()),
    }


def 受理回刷(事件号: str, 回刷次数: int) -> dict:
    """拒回刷闸门：回刷值与读集合实账不符即拒绝，空壳不得把三次刷成零。"""
    实账 = 读事件详情(事件号)
    if 实账 is None:
        return {"接受": False, "原因": "无此事件", "实账次数": None}
    实数 = 实账["尝试次数"]
    if int(回刷次数) != 实数:
        return {
            "接受": False,
            "原因": "空壳回刷与读集合实账不符，拒回刷",
            "实账次数": 实数,
            "回刷次数": int(回刷次数),
        }
    return {
        "接受": True,
        "原因": "与读集合实账一致",
        "实账次数": 实数,
        "指纹": 实账["读轨凭证"]["指纹"],
    }
