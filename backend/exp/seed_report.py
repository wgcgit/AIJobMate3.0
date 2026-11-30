"""种一份假的报告到库里 —— 只为在真浏览器里看页面长什么样。

**为什么需要它**

`.env` 里的 `OPENAI_API_KEY` 目前是占位符，真跑一次分析会 401。
但页面的问题（CSS 塌了、文字没出来、块没对齐）在 jsdom 里一个都看不出来。
所以这里用一个**桩 LLM**（固定返回 JSON，不发网络请求）把整条链路跑一遍，
落一份结构完整的报告，然后拿浏览器去看。

**这个脚本不是产品功能**，别把它当样本数据源用。
真要复现，去跑真的分析。
"""

import sys

from app.db.database import SessionLocal
from app.models.user import User
from app.services.analysis import run_analysis
from app.services.persistence import persist_analysis
from app.services.vocabulary import VocabularyIndex
from app.services.vocabulary_loader import load_index

JD = """负责公司核心交易系统的后端研发，工作内容包括：
1. 使用 Java 与 Spring Boot 开发高并发订单系统，支撑日均千万级请求；
2. 设计 MySQL 分库分表方案，解决单表千万级数据的写入瓶颈；
3. 基于 Redis 做热点缓存与分布式锁，支撑秒杀场景下的库存一致性；
4. 主导 Kafka 消息队列接入，实现订单与履约的异步解耦。

任职要求：
1. 本科及以上学历，计算机相关专业，五年以上服务端开发经验；
2. 必须熟练掌握 Java、JVM 调优与 Spring 生态；
3. 熟悉 MySQL、Redis、Kafka，有高并发系统设计经验者优先；
4. 熟悉 Kubernetes 与 Docker，了解 CI/CD 流程者优先；
5. 有大促保障、容量规划相关经验者优先。
"""

RESUME = """张工，资深后端工程师，2024.03 - 至今，某电商平台 高级后端工程师。
主导订单系统的重构，使用 Java 与 Spring Boot 搭建核心下单链路，日均支撑千万级请求，P99 延迟从 320ms 降到 90ms。
负责 MySQL 分库分表改造，将单表 12 亿数据拆为 64 张分表，查询耗时下降 70%。
使用 Redis 缓存商品热点数据并引入分布式锁，秒杀场景下零超卖。
参与 Kafka 消息队列接入，把履约流程改为异步处理，接口响应时间下降 40%。
2019.06 - 2024.02，某金融科技公司 后端工程师。
参与支付网关开发，使用 Java 对接多家渠道接口，日处理流水 200 万笔。
负责 Redis 集群扩容与缓存击穿治理，通过空值缓存加互斥锁把缓存命中率从 82% 提升到 96%。
本科毕业于某大学 计算机科学与技术专业。
"""

REQUIREMENTS = {
    "requirements": [
        {
            "text": "使用 Java 与 Spring Boot 开发高并发系统",
            "capability_hint": "Java 后端开发",
            "level": "core",
            "paragraph": "职责段",
            "wording": "优先",
            "is_gate": False,
            "gate_rule": None,
            "rubric": {},
            "substitutes": [],
            "quote": "使用 Java 与 Spring Boot 开发高并发订单系统",
        },
        {
            "text": "MySQL 分库分表与查询优化",
            "capability_hint": "MySQL",
            "level": "core",
            "paragraph": "职责段",
            "wording": "优先",
            "is_gate": False,
            "gate_rule": None,
            "rubric": {},
            "substitutes": [],
            "quote": "设计 MySQL 分库分表方案",
        },
        {
            "text": "Redis 缓存与分布式锁",
            "capability_hint": "Redis",
            "level": "core",
            "paragraph": "职责段",
            "wording": "优先",
            "is_gate": False,
            "gate_rule": None,
            "rubric": {},
            "substitutes": [],
            "quote": "基于 Redis 做热点缓存与分布式锁",
        },
        {
            "text": "Kafka 消息队列接入",
            "capability_hint": "Kafka",
            "level": "nice",
            "paragraph": "职责段",
            "wording": "优先",
            "is_gate": False,
            "gate_rule": None,
            "rubric": {},
            "substitutes": [],
            "quote": "主导 Kafka 消息队列接入",
        },
        {
            "text": "本科及以上学历",
            "capability_hint": "学历",
            "level": "must",
            "paragraph": "要求段",
            "wording": "必须",
            "is_gate": True,
            "gate_rule": {
                "required_signals": ["本科", "硕士", "双学士"],
                "min_scale": None,
                "bypassable": True,
            },
            "rubric": {},
            "substitutes": [],
            "quote": "本科及以上学历",
        },
        {
            "text": "熟悉 Kubernetes 与 Docker",
            "capability_hint": "容器编排",
            "level": "nice",
            "paragraph": "要求段",
            "wording": "优先",
            "is_gate": False,
            "gate_rule": None,
            "rubric": {},
            "substitutes": [],
            "quote": "熟悉 Kubernetes 与 Docker",
        },
        {
            "text": "JVM 调优能力",
            "capability_hint": "JVM 调优",
            "level": "core",
            "paragraph": "要求段",
            "wording": "必须",
            "is_gate": False,
            "gate_rule": None,
            "rubric": {},
            "substitutes": [],
            "quote": "熟悉 Java、JVM 调优与 Spring 生态",
        },
    ]
}

EVIDENCE = {
    "evidence": [
        {
            "ev_code": "E01",
            "raw_quote": "主导订单系统的重构，使用 Java 与 Spring Boot 搭建核心下单链路，日均支撑千万级请求，P99 延迟从 320ms 降到 90ms。",
            "source": "工作经历",
            "time_range": {"start_year": 2024, "end_year": 2026},
            "role": "主导",
            "action": "主导订单系统的重构",
            "tech": "Java, Spring Boot",
            "scale": {"value": "千万级请求/日"},
            "result_quant": "P99 延迟从 320ms 降到 90ms",
            "confidence": "high",
        },
        {
            "ev_code": "E02",
            "raw_quote": "负责 MySQL 分库分表改造，将单表 12 亿数据拆为 64 张分表，查询耗时下降 70%。",
            "source": "工作经历",
            "time_range": {"start_year": 2024, "end_year": 2026},
            "role": "主导",
            "action": "负责 MySQL 分库分表改造",
            "tech": "MySQL",
            "scale": {"value": "12 亿数据"},
            "result_quant": "查询耗时下降 70%",
            "confidence": "high",
        },
        {
            "ev_code": "E03",
            "raw_quote": "使用 Redis 缓存商品热点数据并引入分布式锁，秒杀场景下零超卖。",
            "source": "工作经历",
            "time_range": {"start_year": 2024, "end_year": 2026},
            "role": "主导",
            "action": "使用 Redis 缓存商品热点数据",
            "tech": "Redis",
            "scale": None,
            "result_quant": "秒杀场景下零超卖",
            "confidence": "high",
        },
        {
            "ev_code": "E04",
            "raw_quote": "参与 Kafka 消息队列接入，把履约流程改为异步处理，接口响应时间下降 40%。",
            "source": "工作经历",
            "time_range": {"start_year": 2024, "end_year": 2026},
            "role": "参与",
            "action": "参与 Kafka 消息队列接入",
            "tech": "Kafka",
            "scale": None,
            "result_quant": "接口响应时间下降 40%",
            "confidence": "high",
        },
        {
            "ev_code": "E05",
            "raw_quote": "本科毕业于某大学 计算机科学与技术专业。",
            "source": "教育经历",
            "time_range": None,
            "role": "主导",
            "action": "本科毕业于某大学 计算机科学与技术专业",
            "tech": None,
            "scale": None,
            "result_quant": None,
            "confidence": "high",
        },
        {
            "ev_code": "E06",
            "raw_quote": "负责 Redis 集群扩容与缓存击穿治理，通过空值缓存加互斥锁把缓存命中率从 82% 提升到 96%。",
            "source": "工作经历",
            "time_range": {"start_year": 2019, "end_year": 2024},
            "role": "主导",
            "action": "负责 Redis 集群扩容与缓存击穿治理",
            "tech": "Redis",
            "scale": None,
            "result_quant": "缓存命中率从 82% 提升到 96%",
            "confidence": "high",
        },
    ]
}


class StubLLM:
    """固定返回的假模型 —— 不发任何网络请求。"""

    def __init__(self):
        self.calls = 0

    def chat_json(self, system, user, schema_hint="", temperature=0.0, timeout=None):
        self.calls += 1
        if "requirements" in schema_hint:
            return REQUIREMENTS
        if "evidence" in schema_hint:
            return EVIDENCE
        return {}

    def embed(self, text):
        return [0.0] * 768

    def embed_many(self, texts):
        return [[0.0] * 768 for _ in texts]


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
