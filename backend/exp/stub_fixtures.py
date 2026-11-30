"""桩数据 —— **一份，两处用** ✓ ✓

**为什么抽出来** ✓ —— 原来这些常量躺在 `exp/seed_report.py` 里 ✓ ✗
→ 那个脚本是「往库里种一份报告」✓ ✓
→ 而 e2e 要的是「**起一个 HTTP 桩模型** ✓」—— 也得用同一份固定输出 ✓ ✓
→ 两边各写一份的话 ✓ ✗ → **迟早对不上** ✓ ✗ → e2e 测的是「种子脚本那份」还是「桩服务那份」**说不清** ✓ ✗
→ 现在**共用一份** ✓ ✓。

**桩模型不调真模型** ✓ ✓ —— 不发任何网络请求 ✓ ✓
→ 所以 e2e **不花钱、不慢、结果确定** ✓ ✓。

**⚠️ 桩输出刻意带 `<think>` 块** ✓ ✓ —— V2.0 在这里翻过车 ✓
（MiniMax-M2.7 的 `<think>` 把 JSON 提取打坏 ✓ → 结构化**静默降级成规则匹配** ✓ ✗）
→ 桩里就带上 ✓ → e2e 每次都验一遍「**think 块打不坏提取**」✓ ✓。
"""
from __future__ import annotations

import os
import sys
from typing import Any

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from stub_judging import smart_judging_response  # noqa: E402

#: 拿来喂给桩模型的 JD ✓ ✓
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

#: 拿来喂给桩模型的简历 ✓ ✓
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

#: 结构化阶段的固定输出（JD → requirement）✓ ✓
REQUIREMENTS: dict[str, Any] = {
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

#: 证据抽取阶段的固定输出（简历 → evidence）✓ ✓
EVIDENCE: dict[str, Any] = {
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

#: ⚠️ **桩输出外面裹一层 `<think>`** ✓ ✓ —— **故意的** ✓ ✓
#: V2.0 在这里翻过车 ✓ → MiniMax-M2.7 的 think 块**把 JSON 提取打坏** ✓
#: → 结构化**静默降级成规则匹配** ✓ ✗（**不报错、不警告** ✓ ✗ → 只是结果更粗 ✓ ✗）
#: → 桩里带上 ✓ → e2e **每次**都验一遍「think 块打不坏提取」✓ ✓
#: → 不带 think 的桩 ✓ ✗ → **验不到这条** ✓ ✗。
THINK_BLOCK = (
    "<think>\n让用户等一下，我先把要求拆成七条。\n"
    "第一条是 Java 与 Spring Boot 的高并发开发，属于核心项。\n"
    "第五条学历是硬性门槛，必须满足。\n"
    "剩下的按加分项处理。\n</think>\n"
)


# ---------------------------------------------------------------- 失败开关

#: **判定阶段故意失败**的环境变量 ✓ ✓
FAIL_JUDGING_ENV = "STUB_JUDGING_FAIL"

#: **结构化阶段故意失败**的环境变量 ✓ ✓
FAIL_STRUCTURING_ENV = "STUB_STRUCTURING_FAIL"

#: 阶段名 → 桩服务要失败的那个阶段 ✓ ✓
STAGE_JUDGING = "judging"
STAGE_STRUCTURING = "structuring"

#: **schema 提示词 → 阶段名** ✓ ✓ —— 桩服务按这个表决定该不该失败 ✓ ✓
#:
#: ⚠️ **判定的 schema 里也有 `evidence`** ✓ ✗ —— 所以判定排在证据前面 ✓ ✓
#: （跟 `detect_schema` 的认法一致 ✓ ✓）。
STAGE_BY_SCHEMA: dict[str, str] = {
    "requirements": STAGE_STRUCTURING,
    "judging": STAGE_JUDGING,
    "evidence": "evidence",
}


def _env_truthy(value: str | None) -> bool:
    """环境变量是不是「开」✓ ✓ —— 只认几个明确的写法 ✓ ✓。"""
    return str(value or "").strip().lower() in {"1", "true", "yes", "on"}


def failing_stages() -> set[str]:
    """**这个进程里，哪些阶段要故意失败** ✓ ✓

    ## 为什么要有这个 ✓

    报告页上「**降级标记**」和「**顶部告警文案**」这两处，
    **只有模型调用真的失败时才会出现** ✓ ✗ —— 桩模型平时一切正常 ✓ ✓
    → 平时根本看不到那两处渲染 ✓ ✗ → **没验过** ✓ ✗。

    → 所以给桩加一个**开关** ✓ ✓ → 让它在指定阶段**返回错误** ✓ ✓
    → 后端就会走**真的兜底路径** ✓ ✓ → 报告里带 `fallback_error` ✓ ✓。

    ## ⚠️ **默认全关** ✓ ✓

    → 快档 e2e 与 CI 都跑这个桩 ✓ ✓ → 一旦默认开着，**它们的行为就变了** ✓ ✗
    → 所以只有**显式设了环境变量**才失败 ✓ ✓。

    ⚠️ **只影响 HTTP 桩服务** ✓ ✓ —— 进程内的 `StubLLM`（种子脚本用的那份）**不受影响** ✓ ✓
    → 种子报告不会因为开关而变形 ✓ ✓ → 别的用例不会跟着红 ✓ ✓。
    """
    out: set[str] = set()
    if _env_truthy(os.environ.get(FAIL_JUDGING_ENV)):
        out.add(STAGE_JUDGING)
    if _env_truthy(os.environ.get(FAIL_STRUCTURING_ENV)):
        out.add(STAGE_STRUCTURING)
    return out


def chat_payload_for(schema_hint: str, content: str = "") -> dict[str, Any]:
    """按 schema 提示词挑一份固定输出 ✓ ✓。

    ⚠️ **判断依据跟 `StubLLM` 一致** ✓ ✓ —— 靠 `schema_hint` 里有没有
    `requirements` / `evidence` 这两个词 ✓ ✓。

    ⚠️ **judging 阶段要排在 evidence 前面** ✓ ✓ —— 逐项判定的 schema_hint
    里**也含 `evidence`**（它逐条列证据）✓ ✗ → 先判 requirements ✓ ✓
    → 再判 verdict ✓ ✓ → 最后才是 evidence ✓ ✓。
    """
    if "requirements" in schema_hint:
        return REQUIREMENTS
    if "verdict" in schema_hint or schema_hint == "judging":
        return smart_judging_response(content)
    if "evidence" in schema_hint:
        return EVIDENCE
    return {}


class StubLLM:
    """固定返回的假模型 —— **不发任何网络请求** ✓ ✓。

    **给进程内调用用** ✓ ✓（`seed_report.py` / `seed_e2e.py` ✓）。
    **HTTP 版在 `stub_llm_server.py`** ✓ ✓ —— 那份**读同一批常量** ✓ ✓。
    """

    def __init__(self) -> None:
        self.calls = 0

    def chat_json(
        self,
        system: str,
        user: str,
        schema_hint: str = "",
        temperature: float = 0.0,
        timeout: int | None = None,
    ) -> Any:
        self.calls += 1
        return chat_payload_for(schema_hint, user)

    def embed(self, text: str) -> list[float]:
        return [0.0] * 768

    def embed_many(self, texts: list[str]) -> list[list[float]]:
        return [[0.0] * 768 for _ in texts]
