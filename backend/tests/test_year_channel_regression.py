"""D 类回归 —— 年限通道不许翻掉走查已裁「判对」的三条（波 2 Task 3 Step 4）

来源：`backend/exp/packs/走查结论_20261212.md` D 类三条（走查裁决=原清单误报，
判满足是对的，方法债由 V3.2 年限验真通道还）：

| 组 | req_code | 简历实际 | 走查时的判定 |
|---|---|---|---|
| 后端开发_02_same_10_java_backend2 | R15「具备 3 年以上互联网后端开发经验」 | 周工 2018.06 起约 6 年 | 满足/5 |
| 后端开发_03_cross_19_test_in_dev | R15 同上 | 冯工 2020.09 起约 4 年 | 满足/3 |
| 产品经理_01_same_13_product | R12「具备 3 年以上 B 端产品经验」 | 周经理 2018.03 起约 6 年 B 端 | 满足/5 |

**回归判据**：改后仍判「满足」——
- 开关关（默认）：与走查时同一条纯计算路径，必须逐位复现「满足」；
- 开关开：年限通道接管与否**都必须**仍判「满足」——
  三条的简历年限真实 ≥3 年，通道接管只会写出真依据的 reason，
  不许因为接线把这三条翻掉。
（若通道因缺时间数据没接管，断言的就是现状口径本身 —— 如实，不为
  让通道接管而改抽取或判据。）

⚠️ 本文件读**真 MySQL 的模型输入缓存**（`model_input_cache`）⇒
环境不满足（无 DB / 无缓存 / 无 key）时**跳过**，不当作失败。
纯计算路径，零模型调用（`PER_ITEM_MODEL_JUDGING` 在夹具里关掉）。
"""

import json
import os
import sys
from pathlib import Path

import pytest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from app.core.config import settings  # noqa: E402

# 走查结论的三条 (组名, req_code) —— 组名与 manifest_anchor50.json 一字不差
D_CLASS_GROUPS = [
    ("后端开发_02_same_10_java_backend2", "R15"),
    ("后端开发_03_cross_19_test_in_dev", "R15"),
    ("产品经理_01_same_13_product", "R12"),
]

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
MANIFEST = os.path.join(ROOT, "exp", "samples", "manifest_anchor50.json")
SAMPLES = os.path.dirname(MANIFEST)


def _load_inputs(name):
    """组名 → (jd_text, resume_text)；组名不在清单里直接报错（清单改了要同步这里）。"""
    man = json.loads(Path(MANIFEST).read_text(encoding="utf-8"))
    item = next((i for i in man["inputs"] if i["name"] == name), None)
    assert item is not None, f"组 {name} 不在锚定清单里 —— 走查结论与清单对不上了"
    jd = (Path(SAMPLES, item["jd"]).read_text(encoding="utf-8"))
    cv = (Path(SAMPLES, item["resume"]).read_text(encoding="utf-8"))
    return jd, cv


# ---- 环境夹具：真 DB + 缓存 + LLM 客户端；缺一样就整文件跳过


@pytest.fixture(scope="module")
def env():
    try:
        from app.db.database import SessionLocal
        from app.services.llm import LLMClient
        from app.services.vocabulary_loader import load_index
    except Exception as exc:  # noqa: BLE001
        pytest.skip(f"服务依赖不可用：{exc}")
    db = SessionLocal()
    try:
        llm = LLMClient()
        index = load_index(db, with_vectors=False)
    except Exception as exc:  # noqa: BLE001
        db.close()
        pytest.skip(f"DB/LLM 环境不可用：{exc}")
    yield db, llm, index
    db.close()


def _run_group(env, name, year_verify_on, monkeypatch):
    """跑一组：纯计算路径（零模型调用），返回目标 req 的判定结果。"""
    from app.services.analysis import resume_hash, run_analysis
    from app.services.input_cache import load_jd_requirements, load_resume_evidences
    from app.services.structuring import jd_hash

    db, llm, index = env
    jd_text, cv_text = _load_inputs(name)

    s = db
    reqs = load_jd_requirements(s, jd_hash(jd_text))
    evs = load_resume_evidences(s, resume_hash(cv_text))
    if not reqs or not evs:
        pytest.skip(f"组 {name} 的模型输入缓存缺失 —— 跑一次真链路补缓存后再来")

    monkeypatch.setattr(settings, "PER_ITEM_MODEL_JUDGING", False)
    monkeypatch.setattr(settings, "YEAR_VERIFY_ENABLED", year_verify_on)

    result = run_analysis(
        jd_text=jd_text, resume_text=cv_text, llm=llm,
        index=index, alpha=0.0,
        band_thresholds={"优秀": 80, "良好": 60, "一般": 40},
        band_enabled=False, stability_enabled=False,
        stored_requirements=reqs, stored_evidences=evs,
    )
    return result


# ---- 回归用例


@pytest.mark.parametrize("name,req_code", D_CLASS_GROUPS)
def test_d_class_stays_satisfied_with_channel_off(env, monkeypatch, name, req_code):
    """开关关（默认）——与走查时同一条路径，必须复现「满足」。"""
    result = _run_group(env, name, False, monkeypatch)
    target = next((j for j in result.judgements if j.req_code == req_code), None)
    assert target is not None, f"组 {name} 的判定里没有 {req_code}"
    assert target.state == "满足", \
        f"开关关就把走查裁「判对」的 {name}/{req_code} 判成了 {target.state}"


@pytest.mark.parametrize("name,req_code", D_CLASS_GROUPS)
def test_d_class_stays_satisfied_with_channel_on(env, monkeypatch, name, req_code):
    """开关开 —— 通道接管与否都必须仍判「满足」；接管时 reason 是年限真依据。"""
    result = _run_group(env, name, True, monkeypatch)
    target = next((j for j in result.judgements if j.req_code == req_code), None)
    assert target is not None, f"组 {name} 的判定里没有 {req_code}"
    assert target.state == "满足", \
        f"年限通道把走查裁「判对」的 {name}/{req_code} 翻成了 {target.state}（{target.score}）"
    row = (target.search_trace or {}).get("year_verify")
    if row and row.get("took_over"):
        # 通道接管 ⇒ reason 必须是年限真依据（日历年覆盖 + 达标说明）
        assert "日历年覆盖" in target.reason
        assert row["union_years"] >= row["n"], \
            f"接管判满足却年限不足：{row}"
