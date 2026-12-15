"""**留出集扩样派发包**（`exp/build_expand_pack.py`）的守卫 ✓✓

## 守什么 ✓✓

1. **不许写死本机绝对路径** ✓✓
2. **盲标红线守卫是活的** ⇒ 带分数的包必须被拦下 ✓✓⚠️
3. **仓库里的扩样派发包逐件过红线** ✓✓⚠️
4. **扩样不许与已有组重叠** ⇒ 45 个新组与「锚定集 50 / 留出集 81 / DW40 40」的 (jd, resume) 对**零重叠** ✓✓
5. **抽样不许看分数** ⇒ 抽样源只允许是「可零模型重放的完整对宇宙」⇒
   ⇒ **manifest 里不许出现分数/档位字段** ✓✓
6. **新组必须能跑尺子** ⇒ 45 个新组的 JD/简历缓存**必须全命中** ✓✓✓
"""
from __future__ import annotations

import json
import re
import sys
from pathlib import Path

BACKEND = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(BACKEND / "exp"))

import build_expand_pack as P  # noqa: E402

SAMPLES = BACKEND / "exp" / "samples"
TASKS = BACKEND / "exp" / "label_tasks"
MANIFEST = SAMPLES / "manifest_holdout126.json"


def _inputs(name: str) -> list:
    doc = json.loads((SAMPLES / name).read_text(encoding="utf-8"))
    return doc.get("inputs") or []


def test_no_hardcoded_absolute_paths() -> None:
    """**不许写死本机绝对路径** ✓✓"""
    hits = re.findall(r"[A-Za-z]:[\\/]", Path(P.__file__).read_text(encoding="utf-8"))
    assert not hits, f"脚本里有绝对盘符：{hits}"


def test_blind_guard_blocks_forbidden_keys() -> None:
    """**盲标红线守卫是活的** ✓✓⚠️"""
    try:
        P.assert_blind({"组": [{"score": 3.2}]})
    except SystemExit as exc:
        assert "红线" in str(exc)
        return
    raise AssertionError("带分数的包竟然过了守卫 ⇒ 红线守卫失效了")


def test_committed_packs_are_blind() -> None:
    """**仓库里的扩样派发包逐件过红线** ✓✓⚠️"""
    packs = sorted(TASKS.glob("holdout126_r*.json"))
    assert packs, "扩样派发包不在仓库里 ⇒ 派发物没落档"
    for p in packs:
        blob = p.read_text(encoding="utf-8")
        for key in P.FORBIDDEN_KEYS:
            assert f'"{key}"' not in blob, f"{p.name} 里有红线字段：{key}"


def test_expanded_groups_do_not_overlap_existing_sets() -> None:
    """**扩样不许与已有组重叠** ✓✓"""
    used = set()
    for fname in ("manifest_holdout81.json", "manifest_anchor50.json", "manifest_dw40.json"):
        for it in _inputs(fname):
            used.add((it["jd"], it["resume"]))
    added = _inputs("manifest_holdout126.json")[81:]
    assert len(added) == 45, f"扩样组数不对：{len(added)}"
    pairs = [(it["jd"], it["resume"]) for it in added]
    assert len(set(pairs)) == len(pairs), "扩样组里有重复对"
    overlap = sorted(set(pairs) & used)
    assert not overlap, f"扩样组与已有集合重叠：{overlap[:5]}"


def test_manifest_carries_no_scores() -> None:
    """**manifest 不许带分数/档位** ⇒ 抽样不许看分数 ✓✓"""
    blob = MANIFEST.read_text(encoding="utf-8")
    for key in ("score", "band", "level", "分数", "档位", "state"):
        assert f'"{key}"' not in blob, f"manifest 里有 {key} ⇒ 抽样可能看过分数"


def test_new_groups_have_cache_hits() -> None:
    """**新组必须能跑尺子** ⇒ JD/简历缓存全命中 ✓✓✓"""
    import pytest

    from app.db.database import SessionLocal
    from app.models.cache import ModelInputCache
    from app.services.input_cache import load_jd_requirements, load_resume_evidences
    from app.services.structuring import jd_hash
    from app.services.analysis import resume_hash

    added = _inputs("manifest_holdout126.json")[81:]
    sess = SessionLocal()
    try:
        #: ⚠️ **CI 的库是现建的 ⇒ 没有模型输入缓存** ⇒ ⇒ 这一条在 CI 里属于「**没测到**」
        #: （不许为了让 CI 绿就改口径 ⇒ 显式跳过 + 显式写明原因 ✓✓）
        if sess.query(ModelInputCache).count() == 0:
            pytest.skip("本地库没有模型输入缓存 ⇒ 「新组能跑尺子」这条在 CI 里没测到 ✓")
        for it in added:
            jd_path = it["jd"] if "/" in it["jd"] else it["jd"]
            jd_text = (SAMPLES / jd_path).read_text(encoding="utf-8")
            cv_text = (SAMPLES / it["resume"]).read_text(encoding="utf-8")
            assert load_jd_requirements(sess, jd_hash(jd_text)), f"{it['name']} JD 缓存没命中"
            assert load_resume_evidences(sess, resume_hash(cv_text)), f"{it['name']} 简历缓存没命中"
    finally:
        sess.close()


def test_sampling_order_is_hash_based_not_filename() -> None:
    """**🔴 抽样排序键必须是 hash** ⇒ ⇒ 不许用文件名排序 ⚠️⚠️

    ⇒ ⇒ **实测过的坑**：「按文件名取前 N」会专挑 `resume_01…08`（弱简历）⇒
    ⇒ ⇒ **45/45 新组覆盖度 < 0.40 ⇒ 全落层 C** ⇒ ⇒ **把一致率系统性拉低** ⚠️⚠️⚠️
    """
    import hashlib

    jd, r1, r2 = "jd_01_trade.txt", "resume_01_java_basic.txt", "resume_20_frontend_junior.txt"
    key = P._order_key(jd, r1)
    assert key == hashlib.sha256(f"{jd}\x00{r1}".encode("utf-8")).hexdigest()
    #: ⇒ ⇒ **排序键不许依赖文件名** ⇒ ⇒ 两个不同名的简历 ⇒ 顺序与「名字大小」无关 ✓✓
    assert P._order_key(jd, r1) != P._order_key(jd, r2)


def test_new_groups_resume_indexes_are_spread() -> None:
    """**🔴 新 45 组的简历序号必须分散** ⇒ ⇒ 直接钉住「隐性偏差」这个形态 ✓✓⚠️

    ⇒ ⇒ 第一版抽样：1–8 号占 38/45 ⇒ ⇒ **系统性偏弱** ⇒ ⇒ 已作废重做 ✓✓
    ⇒ ⇒ 现在要求：**1–8 号占比不许超过一半** ⇒ ⇒ 偏了就会红 ✓✓
    """
    added = _inputs("manifest_holdout126.json")[81:]
    idx = [int(it["resume"].split("_")[1]) for it in added]
    low = sum(1 for i in idx if i <= 8)
    assert low <= len(idx) / 2, f"1–8 号占 {low}/{len(idx)} ⇒ 又是隐性偏差 ⇒ 停下"


def test_packs_and_manifest_come_from_same_sampling() -> None:
    """**派发包与 manifest 必须来自同一版抽样** ⇒ ⇒ 不许手改其一 ✓✓"""
    added = _inputs("manifest_holdout126.json")[81:]
    pairs = {(it["name"], it["jd"], it["resume"]) for it in added}
    seen = set()
    for p in sorted(TASKS.glob("holdout126_r*.json")):
        doc = json.loads(p.read_text(encoding="utf-8"))
        for g in doc["组"]:
            seen.add((g["name"], g["jd"], g["resume"]))
    assert seen == pairs, "派发包里的组与 manifest 对不上 ⇒ 两版抽样混了 ⇒ 停下"
