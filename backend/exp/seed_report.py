"""种一份假的报告到库里 —— 只为在真浏览器里看页面长什么样。

**为什么需要它**

`.env` 里的 `OPENAI_API_KEY` 目前是占位符，真跑一次分析会 401。
但页面的问题（CSS 塌了、文字没出来、块没对齐）在 jsdom 里一个都看不出来。
所以这里用一个**桩 LLM**（固定返回 JSON，不发网络请求）把整条链路跑一遍，
落一份结构完整的报告，然后拿浏览器去看。

**这个脚本不是产品功能**，别把它当样本数据源用。
真要复现，去跑真的分析。
"""

import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from app.db.database import SessionLocal
from app.models.user import User
from app.services.analysis import run_analysis
from app.services.persistence import persist_analysis
from app.services.vocabulary import VocabularyIndex
from app.services.vocabulary_loader import load_index

from stub_fixtures import JD, RESUME, StubLLM  # noqa: E402


def main():
    db = SessionLocal()
    try:
        user = db.query(User).filter(User.username == "admin").first()
        if user is None:
            print("找不到 admin 用户，先建一个")
            return 1

        index = load_index(db, with_vectors=False)
        llm = StubLLM()

        # 跟 API 层一样：先按 jd_hash 查权重档案，命中就复用。
        # 跑第二次时这里会命中，能直接看到「复用」痕迹。
        from app.models.analysis import WeightProfile
        from app.services.persistence import extract_profile_weights
        from app.services.structuring import jd_hash

        h = jd_hash(JD)
        profile = db.query(WeightProfile).filter(WeightProfile.jd_hash == h).first()
        extracted = extract_profile_weights(profile)
        stored_weights = extracted[0] if extracted else None
        stored_hash = extracted[1] if extracted else None

        result = run_analysis(
            jd_text=JD,
            resume_text=RESUME,
            llm=llm,
            index=index,
            alpha=0.0,
            band_thresholds={"优秀": 80, "良好": 60, "一般": 40},
            band_enabled=True,
            stability_enabled=True,
            stored_weights=stored_weights,
            stored_requirement_set_hash=stored_hash,
        )

        report_id = persist_analysis(
            db,
            user_id=user.id,
            result=result,
            jd_text=JD,
            resume_text=RESUME,
            job_name="高级后端工程师（交易系统）",
            company_name="某电商平台",
            resume_name="张工-后端工程师",
        )
        db.commit()

        print(f"report_id = {report_id}")
        print(f"score    = {result.aggregate.score}")
        print(f"coverage = {result.aggregate.coverage}")
        print(f"band     = {result.band}")
        print(f"stability= {result.stability.to_dict() if result.stability else None}")
        print("notes:")
        for n in result.notes:
            print(f"  - {n}")
        for j in result.judgements:
            print(f"  {j.req_code} {j.state:8s} score={j.score} :: {j.reason}")
        return 0
    finally:
        db.close()


if __name__ == "__main__":
    sys.exit(main())
