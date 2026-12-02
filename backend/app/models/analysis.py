from sqlalchemy import Column, BigInteger, Integer, String, Text, DateTime, ForeignKey, Enum, JSON, Index, Double
from sqlalchemy.sql import func
from app.db.database import Base


class Requirement(Base):
    """JD 结构化后的一条要求项

    PRD §数据表：req_id、text、capability、level、weight、rubric、substitutes、signals、
    gate_rule（JSON）、source_span、conflict
    """

    __tablename__ = "requirements"

    id = Column(BigInteger, primary_key=True, autoincrement=True)
    job_snapshot_id = Column(BigInteger, ForeignKey("job_snapshots.id"), nullable=False, index=True)
    req_code = Column(String(50), nullable=False)          # 本次评分内的稳定编号，如 R01
    text = Column(Text)                                    # 要求原文
    capability = Column(String(200))                       # 对齐到的标准标签名
    capability_tag_id = Column(BigInteger, ForeignKey("standard_ability_tags.id"))
    family_id = Column(String(50), index=True)             # 检索粗筛用的岗位族
    level = Column(Enum("must", "core", "nice", "plus"), nullable=False)
    weight_raw = Column(JSON)                              # 原始权重明细（B/E/因子分解）
    weight = Column(Double)                                # 归一化后的实际权重
    rubric = Column(JSON)                                  # 判据：规模/年限/量化门槛
    substitutes = Column(JSON)                             # 等价能力路径
    signals = Column(JSON)                                 # 本条要求的证据信号
    gate_rule = Column(JSON)                               # 门槛规则；None 表示非门槛项
    source_span = Column(JSON)                             # JD 原文定位 {start,end,quote}
    conflict = Column(Integer, default=0)                  # JD 内部矛盾标记
    created_at = Column(DateTime, server_default=func.now())

    __table_args__ = (
        Index("ix_req_snapshot_code", "job_snapshot_id", "req_code"),
    )


class Evidence(Base):
    """简历证据池

    PRD §数据表：ev_id、source、time_range、role、action、tech、scale、result_quant、
    raw_quote、span、confidence、verified
    """

    __tablename__ = "evidence"

    id = Column(BigInteger, primary_key=True, autoincrement=True)
    resume_snapshot_id = Column(BigInteger, ForeignKey("resume_snapshots.id"), nullable=False, index=True)
    ev_code = Column(String(50), nullable=False)
    source = Column(String(50))                            # 简历段落/区块来源
    time_range = Column(JSON)                              # {start_year,end_year,recent_3y}
    role = Column(Enum("主导", "参与", "旁观"))              # 角色主导程度
    action = Column(Text)                                  # 动作
    tech = Column(Text)                                    # 技术/工具
    scale = Column(JSON)                                   # 规模 {value, unit}
    result_quant = Column(Text)                            # 量化结果
    raw_quote = Column(Text)                               # 逐字原文
    span = Column(JSON)                                    # {start,end}
    confidence = Column(Enum("high", "medium", "low"))
    verified = Column(Integer, default=0)                  # 逐字校验是否通过
    signals = Column(JSON)                                 # 该证据命中的信号
    created_at = Column(DateTime, server_default=func.now())

    __table_args__ = (
        Index("ix_ev_snapshot_code", "resume_snapshot_id", "ev_code"),
    )


class Judgement(Base):
    """逐项判定留痕

    PRD §数据表：req_id、state、score（1–5 单值，未证明为 null）、cited_ev、reason、
    missing、search_trace、model_ver、prompt_ver
    """

    __tablename__ = "judgements"

    id = Column(BigInteger, primary_key=True, autoincrement=True)
    requirement_id = Column(BigInteger, ForeignKey("requirements.id"), nullable=False, index=True)
    state = Column(Enum("满足", "部分满足", "简历未证明"), nullable=False)
    score = Column(Integer)                                # 1–5；未证明为 null
    cited_ev = Column(JSON)                                # 引用的 evidence id 列表
    reason = Column(Text)
    missing = Column(Text)                                 # 缺失点，一句话
    search_trace = Column(JSON)                            # 检索轨迹
    gate_state = Column(Enum("通过", "不通过", "未提及"))    # 门槛三态；非门槛项为 null
    gate_reason = Column(Text)
    model_ver = Column(String(100))
    prompt_ver = Column(String(100))
    sample_round = Column(Integer, default=0)               # 稳定性采样轮次，0 为基线
    created_at = Column(DateTime, server_default=func.now())

    __table_args__ = (
        Index("ix_jdg_req_round", "requirement_id", "sample_round"),
    )


class ReportSnapshot(Base):
    """评分结果快照

    PRD §数据表：report_id、jd_hash、resume_hash、weight_profile、config_version、
    requirement_set_hash、score、coverage、band、stability、high_cost、degraded、version
    """

    __tablename__ = "report_snapshots"

    id = Column(BigInteger, primary_key=True, autoincrement=True)
    user_id = Column(BigInteger, ForeignKey("users.id"), nullable=False, index=True)
    job_snapshot_id = Column(BigInteger, ForeignKey("job_snapshots.id"))
    resume_snapshot_id = Column(BigInteger, ForeignKey("resume_snapshots.id"))
    jd_hash = Column(String(64), nullable=False, index=True)
    resume_hash = Column(String(64), nullable=False, index=True)
    weight_profile = Column(JSON)                          # 本次实际使用的权重档案
    config_version = Column(String(50))
    requirement_set_hash = Column(String(64))
    score = Column(Double)
    coverage = Column(Double)
    band = Column(String(50))                              # 档位；锚定集未达标时为 null
    stability = Column(JSON)                               # {low:bool, range:float, samples:int}
    high_cost = Column(Integer, default=0)
    degraded = Column(Integer, default=0)
    version = Column(String(20), default="3.1")
    llm_calls = Column(Integer, default=0)
    # ⚠️ **拦截与降级日志** —— PRD §上线门槛第 3 条：「编造证据进入报告的数量为零，
    # **拦截日志可查**」。
    # → 引用逐字回查失败的那条证据**确实被剔除了**（`evidence.py` 的 notes），
    #   但这批 notes 以前**既不落库、也不进 API、也没打日志** ⇒ **拦截了却查不到**。
    # → 这一列就是让它**查得到**的地方。
    notes = Column(JSON)                                  # 拦截/降级说明，列表
    # 阶段级耗时 —— PRD §性能与成本要求「逐阶段上报真实完成进度」，
    # 而端到端 95 分位 ≤90 秒这条目标**没有分解就优化不了**。
    stage_timings = Column(JSON)                          # {stage: seconds}
    created_at = Column(DateTime, server_default=func.now())

    __table_args__ = (
        Index("ix_rpt_user_jd", "user_id", "jd_hash"),
    )


class WeightProfile(Base):
    """按 JD 全局共享的权重档案

    PRD §权重第 4 条：主键 jd_hash，权重只依赖 JD 文本，与用户、任何时间无关。
    用户调整的系数单独存，不写回基础权重。
    """

    __tablename__ = "weight_profiles"

    id = Column(BigInteger, primary_key=True, autoincrement=True)
    jd_hash = Column(String(64), nullable=False, index=True)   # 唯一约束在 __table_args__
    requirement_set_hash = Column(String(64))
    weight_profile = Column(JSON)                              # {req_code: {weight, level, ...}}
    alpha_used = Column(Double, default=0)
    prior_version = Column(String(50))
    config_version = Column(String(50))
    created_at = Column(DateTime, server_default=func.now())

    __table_args__ = (
        Index("ux_weight_jd_hash", "jd_hash", unique=True),
    )


class UserWeightAdjust(Base):
    """用户对某条要求的权重调整（与基础权重分离）"""

    __tablename__ = "user_weight_adjusts"

    id = Column(BigInteger, primary_key=True, autoincrement=True)
    user_id = Column(BigInteger, ForeignKey("users.id"), nullable=False, index=True)
    jd_hash = Column(String(64), nullable=False, index=True)
    req_code = Column(String(50), nullable=False)
    coefficient = Column(Double)                              # 0.5 / 1.0 / 1.5
    created_at = Column(DateTime, server_default=func.now())

    __table_args__ = (
        Index("ux_adjust_user_jd_req", "user_id", "jd_hash", "req_code", unique=True),
    )


class Feedback(Base):
    """单条反馈（PRD N7：反馈不影响当前报告分数，不触发重算）"""

    __tablename__ = "feedbacks"

    id = Column(BigInteger, primary_key=True, autoincrement=True)
    judgement_id = Column(BigInteger, ForeignKey("judgements.id"), nullable=False, index=True)
    user_id = Column(BigInteger, ForeignKey("users.id"), nullable=False, index=True)
    type = Column(String(50))                                 # 异议类型
    user_note = Column(Text)
    status = Column(Enum("待复核", "已采纳", "已驳回"), default="待复核")
    reviewer = Column(String(50))
    created_at = Column(DateTime, server_default=func.now())
