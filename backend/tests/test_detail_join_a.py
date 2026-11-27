"""失败测甲（主册）：流水有三次、详情仍为零 → 空红。

复现一号夹具键造三次投递尝试，详情外带尝试列表与流水卡片必须能数出三次，
而不是空白；并依次核对详情/流水/队列/死信/互证五页口径一致。
只允许在见红数出之后改联查。
"""
import os
import tempfile
from pathlib import Path

_tmp = tempfile.mkdtemp()
os.environ.setdefault("数据目录", _tmp)
os.environ.setdefault("夹具目录", str(Path(__file__).resolve().parents[2] / "fixtures"))

from app import seed
from pathlib import Path as _P
import app.db as db
db.库路径 = _P(_tmp) / "投递台.db"
from app.db import 连接
from app.services import 入队, 投递, 签名目录, 夹具, 互证
from app.factory import create_app

夹具键 = "复现一号"
事件号 = "EVT-复现一号"


def setup_module():
    seed.初始化库()
    体 = 夹具.读取(夹具键)
    for item in 体["事件"]:
        入队.建事件(item)
    # 连续三次强制失败：投递尝试表落三条，事件进死信
    for _ in range(3):
        投递.投递一次(事件号, 强制失败=True)


def test_流水确实有三次尝试():
    rows = [r for r in 签名目录.投递列表() if r["事件号"] == 事件号]
    assert len(rows) == 3, "前置：流水页口径下应存在三次投递尝试"


def test_详情尝试次数应数出三次而非零或空白():
    d = 签名目录.事件一条(事件号)
    assert d["尝试次数"] == 3, f"详情次数应为3，实际 {d.get('尝试次数')!r}"
    assert len(d["尝试"]) == 3, "详情外带尝试列表必须列出三条尝试本身"
    assert {t["尝试号"] for t in d["尝试"]} == {
        r["尝试号"] for r in 签名目录.投递列表() if r["事件号"] == 事件号
    }


def test_幽灵计数字段不得外发():
    d = 签名目录.事件一条(事件号)
    assert "尝试计数" not in d, "事件表无此列，详情不得再外发幽灵计数字段"


def test_详情接口与五页口径互证():
    app = create_app()
    c = app.test_client()
    c.post("/api/登录", json={"账号": "admin", "密码": "123456"})

    详情 = c.get(f"/api/事件/{事件号}").get_json()
    assert 详情["尝试次数"] == 3
    assert len(详情["尝试"]) == 3

    流水 = c.get("/api/投递").get_json()
    assert len([r for r in 流水 if r["事件号"] == 事件号]) == 详情["尝试次数"]

    队列 = c.get("/api/事件").get_json()
    assert any(r["事件号"] == 事件号 and r["状态"] == "死信" for r in 队列)

    死信 = c.get("/api/死信").get_json()
    匣 = [r for r in 死信 if r["事件号"] == 事件号]
    assert 匣 and 匣[0]["失败次数"] == 3

    rep = c.post("/api/互证/跑", json={}).get_json()
    assert rep["明细"]["死"] == rep["明细"]["匣"]

    # 库内账实：尝试表真实行数即详情计数来源
    conn = 连接()
    try:
        实 = conn.execute(
            "SELECT COUNT(*) AS c FROM 投递尝试 WHERE 事件号=?", (事件号,)
        ).fetchone()["c"]
    finally:
        conn.close()
    assert 实 == 详情["尝试次数"] == 3
