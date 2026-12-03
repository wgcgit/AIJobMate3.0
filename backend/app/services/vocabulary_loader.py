"""从数据库加载词表索引

V2.0 偏差 #16：每次冷启动要现算 1346 条 embedding，且只存在进程内存里。
V3.1 把词表与同义词从库里读出来构造成内存索引（1346 条规模不需要向量库），
embedding 走 `standard_tag_embeddings` 表持久化，重启即命中。
"""

import json
import logging
from typing import Dict, List, Optional

from sqlalchemy.orm import Session

from app.models.tag import StandardAbilityTag, StandardTagEmbedding, TagSynonym
from app.services.vocabulary import TagEntry, VocabularyIndex

logger = logging.getLogger("aijm_v31.vocabulary")


def load_index(db: Session, with_vectors: bool = True) -> VocabularyIndex:
    """从库里加载完整词表索引。

    词表为空时返回空索引 —— 调用方据此降级（不用原文派生信号硬跑）。
    """
    tags = db.query(StandardAbilityTag).all()
    if not tags:
        logger.warning("词表为空 —— 请先执行 seed/seed_vocabulary.sql")
        return VocabularyIndex([])

    # 同义词按 tag_id 归拢
    synonyms: Dict[int, List[str]] = {}
    for syn in db.query(TagSynonym).all():
        synonyms.setdefault(syn.tag_id, []).append(syn.synonym)

    # 向量按 tag_id 归拢
    vectors: Dict[int, List[float]] = {}
    if with_vectors:
        for emb in db.query(StandardTagEmbedding).all():
            try:
                vectors[emb.tag_id] = json.loads(emb.vector)
            except (ValueError, TypeError):
                logger.warning("标签 %s 的向量解析失败，已忽略", emb.tag_id)

    entries: List[TagEntry] = []
    for t in tags:
        entries.append(TagEntry(
            id=t.id,
            name=t.standard_name,
            family_id=t.family_id or t.level2_domain or "",
            level1=t.level1_category or "",
            desc=t.tag_desc or "",
            canonical_id=t.canonical_id or 0,
            required_signals=_as_list(t.required_signals),
            negative_signals=_as_list(t.negative_signals),
            synonyms=synonyms.get(t.id, []),
            vector=vectors.get(t.id),
        ))

    index = VocabularyIndex(entries)
    logger.info("词表索引已加载：%d 条 / %d 族，向量 %d 条",
                len(entries), len(index.families), len(vectors))
    return index


def _as_list(value) -> List[str]:
    """JSON 列可能是 list、str 或 None"""
    if value is None:
        return []
    if isinstance(value, list):
        return [str(v) for v in value]
    if isinstance(value, str):
        try:
            parsed = json.loads(value)
            return [str(v) for v in parsed] if isinstance(parsed, list) else []
        except (ValueError, TypeError):
            return []
    return []


def save_embeddings(
    db: Session,
    model: str,
    dim: int,
    limit: int = 0,
    batch_size: int = 100,
) -> int:
    """把缺失的标签向量补齐并落库。

    返回新写入的条数。已有的一律跳过 —— 这是修 V2.0 偏差 #16 的关键：
    embedding 必须持久化，不能每次冷启动重算。

    ⚠️ **`limit`** = 最多补几条（0 = 全部）✓ ✓ ⇒ 试跑用 ✓ ✓
    ⚠️ **`batch_size`** = 每多少条提交一次 ✓ ✓
    ⇒ **长跑中断不用从头再来**（已提交的那批还在库里 ✓ ✓）
    ⇒ ⇒ **补 1346 条时中途断了 ⇒ 重跑会接着补** ✓ ✓。
    ⚠️ **`dim`** = 期望的向量维度；**0 = 从第一条成功的向量自动认** ✓ ✓
    ⇒ 之后每一条都要与它一致 ⇒ 对不上 ⇒ **不写**（写进去会污染余弦计算）⇒ 记 warning ✓ ✓。
    ⇒ ⚠️ **模型换了维度但表里已有旧维度的向量** ⇒ 那批不会被重算（按 model 跳过）⇒
    ⇒ **换模型要用新的 model 名** ⇒ 表里自然分桶 ✓ ✓。
    """
    from app.services.llm import EmbeddingUnavailable, LLMClient

    existing = {
        e.tag_id for e in db.query(StandardTagEmbedding)
        .filter(StandardTagEmbedding.model == model)
        .all()
    }
    tags = [t for t in db.query(StandardAbilityTag).all() if t.id not in existing]
    if limit:
        tags = tags[:limit]
    if not tags:
        return 0

    llm = LLMClient()
    written = 0
    failed = 0
    pending = 0
    expect_dim = dim  # 0 = 还没认出来
    for t in tags:
        text = f"{t.standard_name}。{t.tag_desc or ''}".strip()
        try:
            vector = llm.embed(text)
        except EmbeddingUnavailable as e:
            failed += 1
            logger.warning("标签「%s」的向量获取失败：%s", t.standard_name, e)
            continue
        if not expect_dim:
            expect_dim = len(vector)  # 从第一条认 ✓ ✓
        if len(vector) != expect_dim:
            failed += 1
            logger.warning("标签「%s」的向量维度是 %d，期望 %d ⇒ 不写入",
                           t.standard_name, len(vector), expect_dim)
            continue
        db.add(StandardTagEmbedding(
            tag_id=t.id, model=model, dim=len(vector),
            vector=json.dumps(vector),
        ))
        written += 1
        pending += 1
        if pending >= batch_size:
            db.commit()
            pending = 0

    db.commit()
    logger.info("向量补齐完成：新写 %d 条，失败 %d 条", written, failed)
    return written
