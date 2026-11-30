"""真跑一次分析 —— 调真实模型，走完整链路。

跟 seed_report.py 的区别：那个用桩模型，这个用真模型。
用来验证「代码在真机上跑不跑得通」，不是用来产报告。

用法：
    PYTHONIOENCODING=utf-8 PYTHONPATH=. .venv/Scripts/python.exe exp/live_run.py
"""

import sys

from app.db.database import SessionLocal
from app.models.user import User
from app.services.analysis import run_analysis
from app.services.llm import LLMClient
from app.services.vocabulary_loader import load_index

JD = """高级后端工程师（交易系统）

岗位职责：
- 主导订单系统的后端架构设计与开发
- 负责核心链路的性能优化与稳定性建设
- 设计并落地 MySQL 数据库模型与索引方案

任职要求：
- 精通 Java，使用 Spring Boot / Spring Cloud 构建服务
- 熟悉 MySQL 数据库设计与性能优化，具备慢查询治理经验
- 熟悉 Redis 缓存设计，了解分布式锁
- 3 年以上以上互联网后端开发经验
- 本科及以上学历，计算机相关专业
- 具备良好的沟通与协作能力

加分项：
- 有高并发、秒杀场景经验者优先
- 熟悉 Kafka 消息队列
"""

RESUME = """张工
高级后端工程师 | 6 年经验
手机 138-0000-0000 | 邮箱 zhang@example.com

工作经历

2023.06 - 至今  某电商平台  高级后端工程师
- 主导订单系统的后端开发，使用 Java 与 Spring Boot 搭建下单链路，
  日订单量 200 万，接口 P99 从 800ms 优化到 120ms
- 负责 MySQL 分库分表改造，慢查询从 1.2 万条降到 30 条
- 引入 Redis 缓存与分布式锁，大促期间库存超卖问题解决

2020.07 - 2023.05  某科技公司  后端工程师
- 参与订单中台开发，负责接口编写与联调
- 使用 MySQL 进行数据建模，编写复杂 SQL 报表

教育背景
2016.09 - 2020.06  XX 大学  软件工程  本科

技能
Java、Spring Boot、MySQL、Redis、Git
"""


def main():
    db = SessionLocal()
    try:
        user = db.query(User).filter(User.username == "admin").first()
        if user is None:
            print("找不到 admin 用户")
            return 1

        index = load_index(db, with_vectors=False)
        llm = LLMClient()

        def progress(stage, done, total, msg=""):
            print(f"  [{stage}] {done}/{total} {msg}")

        result = run_analysis(
            jd_text=JD,
            resume_text=RESUME,
            llm=llm,
            index=index,
            alpha=0.0,
            band_thresholds={"优秀": 80, "良好": 60, "一般": 40},
            band_enabled=True,
            stability_enabled=True,
            progress=progress,
        )

        print("\n=== 结果 ===")
        print(f"分数    = {result.aggregate.score}")
        print(f"覆盖度  = {result.aggregate.coverage}")
        print(f"档位    = {result.band}")
        print(f"降级    = {result.degraded}")
        print(f"调用数  = {llm.meter.to_dict()}")
        print("\n=== 判定 ===")
        for j in result.judgements:
            print(f"  {j.req_code} {j.state:8s} score={j.score} :: {j.reason}")
        print("\n=== 备注 ===")
        for n in result.notes:
            print(f"  - {n}")
        return 0
    finally:
        db.close()


if __name__ == "__main__":
    sys.exit(main())
