"""失败测乙（副册）：空表对账把漏联影子误标成确实没有尝试 → 零红。

零尝试事件在旧轨（漏联）与读集合轨（真联过、结果就是零）下必须可区分；
切流须锁定真实读指纹、开启拒回刷，空壳不得把已有尝试刷成零次；
详情页不得再读幽灵列、不得清空服务端返回的尝试列表。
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
from app.services import 入队, 投递, 签名目录, join
from app.services import 详情读集合 as 读集合
from app.factory import create_app


def setup_module():
    seed.初始化库()


def _零尝试事件() -> str:
    return 入队.建事件(
        {"事件类型": "zero.probe", "端点键": "ep-notify", "载荷摘要": "从未投递"}
    )["事件号"]


def _三尝试事件() -> str:
    eid = 入队.建事件(
        {"事件类型": "triple.fail", "端点键": "ep-billing", "载荷摘要": "三连败"}
    )["事件号"]
    for _ in range(3):
        投递.投递一次(eid, 强制失败=True)
    return eid


def test_切流前漏联影子不得被当成确实没有尝试():
    零号 = _零尝试事件()
    # 切流前：活动读轨仍是旧轨，读集合未发过任何归档凭证，
    # 此时无人为这个“零”背书，它只是漏联影子，不能被当成对账确认过的零
    态 = 读集合.切流账册状态()
    assert 态["active_read"] == "old_track"
    assert 态["reject_refresh"] is False
    assert all(零号 not in r["键"] for r in join.archive_rows()), "切流前不得存在该事件的读指纹归档"

    # 旁路读集合：真联过尝试表，零是联查结果而非影子，带读轨凭证
    真 = 读集合.读事件详情(零号)
    assert 真["尝试次数"] == 0
    assert 真["尝试"] == []
    assert 真["读来源"] == "读集合"
    assert 真["读轨凭证"]["指纹"] and 真["读轨凭证"]["指纹"] != "stale-fp"

    # 切流前面板必须承认未对齐，不允许假绿
    snap = join.dashboard()
    assert snap["truth"] == join._BAD
    assert snap["aligned"] is False


def test_切流锁真实指纹并开启拒回刷():
    三号 = _三尝试事件()
    rep = 读集合.切流落账(note="详情补联尝试表")
    assert rep["active_read"] == "cutover_book"
    assert rep["reject_refresh"] is True
    assert rep["cutover_fp"] not in ("", "stale-fp")

    snap = join.dashboard()
    assert snap["aligned"] is True
    assert snap["truth"] == join._OK

    # 切流后详情改读读集合：三次仍数得出，零尝试仍是带凭证的零
    assert 签名目录.事件一条(三号)["尝试次数"] == 3
    零号 = _零尝试事件()
    d = 签名目录.事件一条(零号)
    assert d["尝试次数"] == 0 and d["读来源"] == "读集合"


def test_空壳回刷不得把已有三次刷成零():
    三号 = _三尝试事件()
    真指纹 = 读集合.读指纹(三号)
    # 空壳带着零次来对账
    判 = 读集合.受理回刷(三号, 0)
    assert 判["接受"] is False
    # 真实读集合的同值回刷允许，且计数纹丝不动
    判2 = 读集合.受理回刷(三号, 3)
    assert 判2["接受"] is True
    assert 读集合.读指纹(三号) == 真指纹
    assert 签名目录.事件一条(三号)["尝试次数"] == 3


def test_详情页契约_不读幽灵列不清空尝试():
    app = create_app()
    html = app.test_client().get("/事件详情.html").get_data(as_text=True)
    assert "尝试计数" not in html, "详情页不得再读不存在的计数字段"
    assert "尝试=[]" not in html and "尝试 = []" not in html, "详情页不得清空服务端尝试列表"
    assert "尝试次数" in html, "详情页应展示服务端联查得到的尝试次数"
