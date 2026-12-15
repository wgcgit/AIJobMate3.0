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
