from sqlalchemy import Column, BigInteger, String, Text, DateTime, ForeignKey
from sqlalchemy.sql import func
from app.db.database import Base


class JobSnapshot(Base):
    """JD 快照 —— 每次评分保存输入的 JD 原文（保证可复现）"""
    __tablename__ = "job_snapshots"

    id = Column(BigInteger, primary_key=True, autoincrement=True)
    user_id = Column(BigInteger, ForeignKey("users.id"), nullable=False, index=True)
    report_id = Column(BigInteger, ForeignKey("report_snapshots.id"), nullable=True, index=True)
    job_name = Column(String(200))
    company_name = Column(String(200))
    content = Column(Text)
    jd_hash = Column(String(64), index=True)
    created_at = Column(DateTime, server_default=func.now())


class ResumeSnapshot(Base):
    """简历快照 —— 每次评分保存输入的简历原文"""
    __tablename__ = "resume_snapshots"

    id = Column(BigInteger, primary_key=True, autoincrement=True)
    user_id = Column(BigInteger, ForeignKey("users.id"), nullable=False, index=True)
    report_id = Column(BigInteger, ForeignKey("report_snapshots.id"), nullable=True, index=True)
    name = Column(String(200))
    content = Column(Text)
    resume_hash = Column(String(64), index=True)
    created_at = Column(DateTime, server_default=func.now())
