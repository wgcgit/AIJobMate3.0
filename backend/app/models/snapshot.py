from sqlalchemy import Column, BigInteger, String, Text, DateTime, ForeignKey
from sqlalchemy.sql import func
from app.db.database import Base


class JobSnapshot(Base):
    """JD 快照 —— 每次评分保存输入的 JD 原文（保证可复现）"""
    __tablename__ = "job_snapshots"

    id = Column(BigInteger, primary_key=True, autoincrement=True)
    user_id = Column(BigInteger, ForeignKey("users.id"), nullable=False, index=True)
    # 不设外键：report_snapshots.job_snapshot_id 已经指向本表，
    # 双向外键会形成建表循环（SQLAlchemy 无法排序，MySQL 也难处理）。
    report_id = Column(BigInteger, index=True)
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
    report_id = Column(BigInteger, index=True)
    name = Column(String(200))
    content = Column(Text)
    resume_hash = Column(String(64), index=True)
    created_at = Column(DateTime, server_default=func.now())
