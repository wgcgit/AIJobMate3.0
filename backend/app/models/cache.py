from sqlalchemy import Column, BigInteger, String, Text, DateTime, Enum, UniqueConstraint, JSON
from sqlalchemy.sql import func
from app.db.database import Base


class LLMExtractionCache(Base):
    """LLM 调用缓存

    V3.1 改造：键扩展为 (user_id, content_hash, content_type, stage)，
    因为同一份文本在「结构化」「证据抽取」「判定」三个阶段的产出不同。
    """
    __tablename__ = "llm_extraction_cache"

    id = Column(BigInteger, primary_key=True, autoincrement=True)
    user_id = Column(BigInteger, nullable=False, index=True)
    content_hash = Column(String(64), nullable=False)
    content_type = Column(Enum("jd", "resume"), nullable=False)
    stage = Column(String(50), nullable=False, default="extract")
    extracted_tags = Column(Text, nullable=False)   # JSON string
    created_at = Column(DateTime, server_default=func.now())

    __table_args__ = (
        UniqueConstraint("user_id", "content_hash", "content_type", "stage", name="uk_user_content_stage"),
    )


# ⚠️ **两张缓存表不是一回事** ✓ ✓ —— 不许混用、不许合并 ✓ ✗
#
# | | `llm_extraction_cache` | `model_input_cache` |
# |---|---|---|
# | 装什么 | **标签**（抽取出来的能力标签） | **结构化结果**（要求集 / 证据集） |
# | 键 | `(user_id, content_hash, content_type, stage)` | `(kind, content_hash)` |
# | 隔离 | **按用户**隔离 | **按内容哈希全局共享** |
# | 状态 | 建了表，**至今没有任何读写** | V3.1 门槛 2 修法 ① 在用 |
#
# 「按用户隔离」与「全局共享」是**相反**的两件事：
# PRD §权重第 4 条要的是「同一 jd_hash 只允许一条记录，命中即返回既有权重」
# —— 那必须**全局**共享 ⇒ 装不进这张按用户隔离的表 ✓ ✗。
#
# 另建一张表的另一个理由：**结构化结果不是标签**。
# 要求集是十几个要求对象（层级、措辞、门槛规则、原文定位），
# 证据集是十几条证据（时间范围、角色、量化、逐字回查结果）——
# 塞进 `extracted_tags` 那个 Text 列是硬塞 ✓ ✗。


class ModelInputCache(Base):
    """**模型输入缓存** —— 结构化要求集与简历证据集

    ⚠️ **不是评分结果缓存** ✓ ✓ —— PRD §性能与成本说的
    「单任务模型调用超过 40 次时，该次评分不写缓存」指的是
    **评分结果缓存**（命中即直接返回那份报告，`ReportSnapshot` 那一套）。

    本表装的是**纯函数的记忆化**：

    | kind | 内容哈希 | 装什么 | 为什么能缓存 |
    |---|---|---|---|
    | `jd_requirements` | `jd_hash` | JD 结构化出来的要求集 | 要求集是 JD 文本的纯函数 —— 模型只是每次重新推了一遍 |
    | `resume_evidences` | `resume_hash` | 简历抽出来的证据集 | 证据集是简历文本的纯函数 |

    ⇒ 命中即**不重跑那两次模型调用** ✓ ✓
    ⇒ 上游方差**归零** ✓ ✓
    ⇒ 同一份 JD 的要求集不再每次都变 ⇒ 权重档案**真的**对得上
    （PRD §权重第 4 条「不重算」才成立）✓ ✓。
    """

    __tablename__ = "model_input_cache"

    id = Column(BigInteger, primary_key=True, autoincrement=True)
    kind = Column(String(24), nullable=False)          # jd_requirements / resume_evidences
    content_hash = Column(String(64), nullable=False)   # jd_hash / resume_hash
    payload = Column(JSON, nullable=False)              # 结构化结果本体
    created_at = Column(DateTime, server_default=func.now())

    __table_args__ = (
        UniqueConstraint("kind", "content_hash", name="uk_model_input_cache"),
    )
