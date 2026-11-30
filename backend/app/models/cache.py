from sqlalchemy import Column, BigInteger, String, Text, DateTime, Enum, UniqueConstraint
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
