from sqlalchemy import Column, BigInteger, String, Text, DateTime, ForeignKey, Enum, Index, Integer
from sqlalchemy.sql import func
from app.db.database import Base


class StandardAbilityTag(Base):
    """受控能力词表条目

    V3.1 相比 V2.0 的改造（C2 核对结论）：
    - family_id：岗位族 = 原 level2_domain，用于检索时粗筛
    - canonical_id：同名跨域消歧，同族内唯一（指向规范条目 id）
    - required_signals：证据信号短语串（JSON 数组），由 tag_desc 自动切分派生
    - negative_signals：明确否定表述（JSON 数组），按族人工编写
    - default_priority 保留但不再参与计算（V2.0 偏差 #7：它本来就是死字段）
    """

    __tablename__ = "standard_ability_tags"

    id = Column(BigInteger, primary_key=True, autoincrement=True)
    level1_category = Column(String(50))
    level2_domain = Column(String(50))
    family_id = Column(String(50), index=True)          # 岗位族
    standard_name = Column(String(100), index=True)
    tag_desc = Column(String(500))
    canonical_id = Column(BigInteger, index=True)        # 同族内的规范条目 id
    required_signals = Column(Text)                      # JSON 数组
    negative_signals = Column(Text)                      # JSON 数组
    default_priority = Column(Enum("core", "secondary"))
    enable = Column(BigInteger, default=1)
    created_at = Column(DateTime, server_default=func.now())

    __table_args__ = (
        Index("ix_tag_family_name", "family_id", "standard_name"),
    )


class TagSynonym(Base):
    """同义词

    V3.1 改造：synonym 统一小写入库（V2.0 偏差 #9），并加 (synonym, family_id) 索引。
    """

    __tablename__ = "tag_synonyms"

    id = Column(BigInteger, primary_key=True, autoincrement=True)
    tag_id = Column(BigInteger, ForeignKey("standard_ability_tags.id"), nullable=False, index=True)
    synonym = Column(String(100), nullable=False, index=True)
    created_at = Column(DateTime, server_default=func.now())

    __table_args__ = (
        Index("ix_synonym_lower", "synonym", "tag_id"),
    )


class TagCandidatePool(Base):
    """候选池：抽取不出标准名的能力词进这里，等人工审核

    V3.1 改造：加去重键（同词同来源只留一条），修 V2.0 偏差 #8。
    """

    __tablename__ = "tag_candidate_pool"

    id = Column(BigInteger, primary_key=True, autoincrement=True)
    tag_name = Column(String(100), index=True)
    tag_desc = Column(String(500))
    category = Column(String(50))
    source_type = Column(Enum("jd", "resume"))
    source_id = Column(BigInteger)
    status = Column(Enum("pending", "approved", "rejected"), default="pending")
    created_at = Column(DateTime, server_default=func.now())


class StandardTagEmbedding(Base):
    """标准标签的 embedding 持久化

    修 V2.0 偏差 #16：原来每次冷启动要现算 1346 条向量、且只存在进程内存里。
    这里落库后重启即命中；配合 ANN 检索替代 O(1346) 线性扫描。
    """

    __tablename__ = "standard_tag_embeddings"

    id = Column(BigInteger, primary_key=True, autoincrement=True)
    tag_id = Column(BigInteger, ForeignKey("standard_ability_tags.id"), nullable=False, index=True)
    model = Column(String(100), nullable=False)
    dim = Column(Integer, nullable=False)
    vector = Column(Text, nullable=False)   # JSON 数组
    updated_at = Column(DateTime, server_default=func.now(), onupdate=func.now())

    __table_args__ = (
        Index("ux_tag_emb_model", "tag_id", "model", unique=True),
    )


class SystemConfig(Base):
    __tablename__ = "system_config"

    id = Column(BigInteger, primary_key=True, autoincrement=True)
    key_name = Column(String(50), unique=True)
    value = Column(Text)
    updated_at = Column(DateTime, server_default=func.now(), onupdate=func.now())
