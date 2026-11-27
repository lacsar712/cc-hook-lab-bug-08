"""争用失败测（次册）：高低两单同时打开详情，空白互相覆盖 → 白红。

两个会话并发反复打开「三次尝试的高单」与「零尝试的低单」，
每次都必须拿到各自准确的计数与尝试列表，不允许零单的空白把高单缓存成零。
"""
import os
import tempfile
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path as _P

_tmp = tempfile.mkdtemp()
os.environ.setdefault("数据目录", _tmp)
os.environ.setdefault("夹具目录", str(_P(__file__).resolve().parents[2] / "fixtures"))

from app import seed
import app.db as db
db.库路径 = _P(_tmp) / "投递台.db"
from app.services import 入队, 投递, 签名目录
from app.services import 详情读集合 as 读集合
from app.factory import create_app

轮次 = 25


def setup_module():
    seed.初始化库()
    # 补联切流到位，详情走读集合轨（真实运行态）
    读集合.切流落账(note="争用前置补联")


def _两单():
    高 = 入队.建事件(
        {"事件类型": "high.fail", "端点键": "ep-billing", "载荷摘要": "高单三连败"}
    )["事件号"]
    for _ in range(3):
        投递.投递一次(高, 强制失败=True)
    低 = 入队.建事件(
        {"事件类型": "low.idle", "端点键": "ep-notify", "载荷摘要": "低单零尝试"}
    )["事件号"]
    return 高, 低


def test_服务层双单并发互不覆盖():
    高, 低 = _两单()

    def 取(eid):
        return 签名目录.事件一条(eid)

    with ThreadPoolExecutor(max_workers=2) as pool:
        futs = []
        for i in range(轮次):
            futs.append(pool.submit(取, 高 if i % 2 == 0 else 低))
        结果 = [f.result() for f in futs]

    高果 = [r for r in 结果 if r["事件号"] == 高]
    低果 = [r for r in 结果 if r["事件号"] == 低]
    assert len(高果) >= 轮次 // 2 and len(低果) >= 轮次 // 2
    assert all(r["尝试次数"] == 3 and len(r["尝试"]) == 3 for r in 高果), "高单被空白覆盖成零"
    assert all(r["尝试次数"] == 0 and r["尝试"] == [] for r in 低果), "低单不应反被污染"
    assert all(r["读来源"] == "读集合" for r in 结果)


def test_双会话HTTP并发打开详情():
    高, 低 = _两单()
    app = create_app()

    def 一会话(eid):
        c = app.test_client()
        c.post("/api/登录", json={"账号": "admin", "密码": "123456"})
        本地 = []
        for _ in range(轮次):
            r = c.get(f"/api/事件/{eid}").get_json()
            本地.append((r["尝试次数"], len(r["尝试"])))
        return eid, 本地

    with ThreadPoolExecutor(max_workers=2) as pool:
        高报, 低报 = list(pool.map(一会话, (高, 低)))

    assert 高报[0] == 高
    assert all(n == 3 and m == 3 for n, m in 高报[1]), "高单会话被零单空白覆盖"
    assert 低报[0] == 低
    assert all(n == 0 and m == 0 for n, m in 低报[1]), "低单会话被高单污染"
