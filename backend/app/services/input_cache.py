"""模型输入缓存 —— **要求集**与**证据集**的存取

## 为什么有它 ✓ ✓

PRD §上线门槛第 2 条：「同一输入连跑三次，极差不大于 8 的比例不低于 90%」。
实测（`docs/V3.1-稳定性实测报告.md` §2）把方差拆成两半：

| 来源 | 方差 | 修法 |
|---|---|---|
| 上游（结构化 + 抽证，**2 次模型调用**） | **5.28 分** | **本模块** ✓ ✓ |
| 判定（21 次模型调用） | 5.22 分 | 修法 ①（`model_judging._counted_accepted`）✓ ✓ |

上游那 5.28 分的根因是：**同一份 JD 每次结构化出来的要求集都不一样**
⇒ 要求集哈希每次都变 ⇒ 权重档案**永远对不上** ⇒
PRD §权重第 4 条「同一 jd_hash 不重算」在生产上**根本不成立** ✓ ✗。

⇒ 把要求集与证据集**按内容哈希缓存起来**，命中即复用 ✓ ✓：
- 上游方差**归零** ✓ ✓；
- 同一份 JD 的权重**真的**全局共享 ✓ ✓（PRD 合规 ✓ ✓）；
- **省 2 次模型调用/次** ✓ ✓（≈ 9% 的预算 ✓ ✓）。

## 缓存的是什么 ✓ ✓ —— **不是评分结果** ✓ ✗

| | 本模块 | 评分结果缓存 |
|---|---|---|
| 装什么 | **纯函数**的记忆化（要求集 / 证据集） | 一次评分的完整结果 |
| 键 | `(kind, content_hash)` | 报告快照 |
| 命中后 | **跳过那两次模型调用**，其余照跑 | **直接返回那份报告** |

PRD §性能与成本说的「单任务模型调用超过 40 次时，该次评分不写缓存」
指的是**评分结果缓存** ✓ ✓ —— 本模块不是它 ✓ ✓。

## 要求集**必须在「对齐之前」缓存** ✓ ✓

⚠️ **这是本模块最容易踩的坑** ✓ ✓。

对齐（`alignment.align_requirements`）会**改写**要求项的 `capability`
（换成词表标签名）与 `signals`（回填证据信号）。
而对齐的检索查询串是 **`retrieval_query(r.capability, r.text)`** ⇒
缓存了对齐**之后**的要求集 ⇒ 再对齐时查的是**标签名**而不是原始能力名
⇒ 挂靠到**另一个标签** ⇒ 信号全集变了 ⇒ 命中数变了 ⇒ **分数变了** ✓ ✗。

⇒ 缓存**对齐前**的要求集 ⇒ 每次重跑都重新对齐 ✓ ✓
⇒ 对齐是**纯检索、零模型调用** ✓ ✓ ⇒ 重对齐不花模型调用、不引入方差 ✓ ✓。
（顺带的好处：词表改了以后，缓存里的要求集会**跟着新词表**重新对齐 ✓ ✓ ——
缓存对齐后的结果就会把旧词表的错永久冻住 ✓ ✗。）

## 缓存键**含提示词版本** ✓ ✓

⚠️ **改了提示词不改键 ⇒ 旧缓存继续被复用** ✓ ✗ ——
提示词改了等于没改 ✓ ✗（而且很难发现：分数悄悄变成旧口径的 ✓ ✗）。

⇒ 键 = `sha256(kind + 提示词版本 + 内容哈希)` ✓ ✓
⇒ **版本常量住在提示词旁边** ✓ ✓
（`structuring.STRUCTURING_PROMPT_VERSION` / `evidence.EVIDENCE_PROMPT_VERSION`）✓ ✓
⇒ **改提示词就要 bump 版本** ✓ ✓ —— 改一处、失效一次 ✓ ✓。

⚠️ **老行会留在库里** ✓ ✓ —— 键变了 ⇒ 老行再也命中不了 ✓ ✓
（占点地方，不影响正确性 ✓ ✓；要清就按 kind 清 ✓ ✓）。

## 「正本」语义 —— **先到先得，不许覆盖** ✓ ✓

⚠️ **这是 2026-12-16 实跑踩出来的坑** ✓ ✓（`docs/V3.2-判定层改造-抽证绑定实跑报告-v0.md` §12）✓ ✓：
同一份 JD **并发**提交三条分析时，三条**同时**未命中缓存（缓存是分析**结束**才写的）✓ ✗
⇒ 三条各自跑了一次结构化 ⇒ **出了三套不同的要求集**（23 / 22 / 21 条）✓ ✗
⇒ `requirement_set_hash` 三个值 ⇒ 权重档案**永远对不上** ✓ ✗
⇒ PRD §权重第 4 条「同一 jd_hash 不重算」在生产上**根本不成立** ✓ ✗
⇒ **「同一份 JD 的分数会飘」不是判据的问题，是要求集本身在飘** ✓ ✓。

⇒ 修法：**结构化一跑完就把要求集「发布」成这份 JD 的正本** ✓ ✓，
发布是**先到先得**（谁先提交谁是正本，后来者**采用正本**而不是自己的）✓ ✓
⇒ 并发的同一份 JD **收敛到同一套要求集** ⇒ 权重档案对得上 ⇒ 分数可比 ✓ ✓。

⚠️ **正本一旦定下就不许被覆盖** ✓ ✓ ——
否则「谁最后写谁赢」⇒ 缓存内容随最后一次跑动漂移 ⇒ 等于没缓存 ✓ ✗。
（唯一例外：**正本的结构对不上现在的字段**（老数据 / 字段改过）⇒ 覆盖重写 ✓ ✓。）

## 本模块只做存取，不做业务判断 ✓ ✓

「什么时候该复用、什么时候该重算」是编排层（`analysis.run_analysis`）的事 ✓ ✓。
本模块只回答「缓存里有 / 没有」✓ ✓。
"""

from __future__ import annotations

import hashlib
from dataclasses import asdict
from typing import Any, Callable, Dict, List, Optional, Sequence

from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.models.cache import ModelInputCache
from app.services.evidence import EVIDENCE_PROMPT_VERSION, EvidenceBlock
from app.services.structuring import (
    STRUCTURING_PROMPT_VERSION,
    StructuredRequirement,
)

# 两种缓存 —— 与 `ModelInputCache.kind` 的取值一一对应 ✓ ✓
KIND_JD_REQUIREMENTS = "jd_requirements"
KIND_RESUME_EVIDENCES = "resume_evidences"

# **每种缓存对应的提示词版本** ✓ ✓ —— 键里要带上它 ✓ ✓
_PROMPT_VERSION_BY_KIND = {
    KIND_JD_REQUIREMENTS: STRUCTURING_PROMPT_VERSION,
    KIND_RESUME_EVIDENCES: EVIDENCE_PROMPT_VERSION,
}


def _cache_key(kind: str, content_hash: str) -> str:
    """缓存键 = `sha256(kind + 提示词版本 + 内容哈希)` ✓ ✓

    ⚠️ **版本必须在键里** ✓ ✓ ——
    提示词改了、版本没 bump ⇒ 旧缓存继续被命中 ⇒ 提示词改了等于没改 ✓ ✗。
    （2026-12-03 补上这一层：抽证提示词从 v1 到 v2 就是靠它自动失效的 ✓ ✓）
    """
    if not content_hash:
        return ""
    version = _PROMPT_VERSION_BY_KIND.get(kind, "v0")
    raw = f"{kind}:{version}:{content_hash}"
    return hashlib.sha256(raw.encode("utf-8")).hexdigest()


def _load(db: Session, kind: str, content_hash: str) -> Optional[Any]:
    """取一行缓存 —— 没有就返回 None ✓ ✓"""
    if not content_hash:
        return None
    return (
        db.query(ModelInputCache)
        .filter(
            ModelInputCache.kind == kind,
            ModelInputCache.content_hash == _cache_key(kind, content_hash),
        )
        .first()
    )


def _store(db: Session, kind: str, content_hash: str, payload: Any) -> None:
    """写一行缓存 —— **同一 (kind, 版本, hash) 只有一条** ✓ ✓

    PRD §权重第 4 条的同一个精神：「同一 jd_hash 只允许一条记录」✓ ✓。
    已有就更新（要求集结构变了要跟上），没有就新建 ✓ ✓。
    """
    if not content_hash or payload is None:
        return
    row = _load(db, kind, content_hash)
    if row is None:
        db.add(ModelInputCache(
            kind=kind,
            content_hash=_cache_key(kind, content_hash),
            payload=payload,
        ))
    else:
        row.payload = payload
    db.flush()


def _publish(
    db: Session,
    kind: str,
    content_hash: str,
    payload: Any,
    parse: Callable[[Any], Optional[Any]],
) -> Any:
    """把 payload 发布成这份内容哈希的**正本**，返回**正本** ✓ ✓

    语义（**先到先得**）✓ ✓：
    - 库里没有 ⇒ 自己就是正本 ⇒ 写进去、返回自己 ✓ ✓
    - 库里已有且**结构对得上** ⇒ 库里那份才是正本 ⇒ **不覆盖**、返回它 ✓ ✓
    - 库里已有但**结构对不上**（老数据 / 字段改过）⇒ 当作没有 ⇒ 覆盖重写 ✓ ✓

    并发兜底 ✓ ✓：两人同时发布 ⇒ 唯一约束（`kind` + `content_hash`）让**一个人赢** ✓ ✓
    ⇒ 输的那个 IntegrityError ⇒ 回读正本、采用它 ✓ ✓
    ⇒ **同一份 JD 并发跑多少条，最后都收敛到同一套要求集** ✓ ✓。
    """
    if not content_hash or payload is None:
        return payload
    key = _cache_key(kind, content_hash)
    try:
        # 用 SAVEPOINT 兜住唯一约束冲突 —— 冲突不能把整个事务废掉 ✓ ✓
        with db.begin_nested():
            db.add(ModelInputCache(kind=kind, content_hash=key, payload=payload))
            db.flush()
        # 自己就是正本 ⇒ 返回**对象形态**（payload 是字典形态）✓ ✓
        return parse(payload) if parse(payload) is not None else payload
    except IntegrityError:
        pass
    # 别人抢先发布了 ⇒ 读他的正本 ✓ ✓
    row = (
        db.query(ModelInputCache)
        .filter(
            ModelInputCache.kind == kind,
            ModelInputCache.content_hash == key,
        )
        .with_for_update()
        .first()
    )
    if row is None:  # 极少见：冲突了却读不到 ⇒ 当自己赢
        return parse(payload) if parse(payload) is not None else payload
    parsed = parse(row.payload)
    if parsed is None:
        # 正本的结构对不上现在的字段 ⇒ 覆盖重写 ✓ ✓
        row.payload = payload
        db.flush()
        return parse(payload) if parse(payload) is not None else payload
    return parsed


def _parse_requirements(payload: Any) -> Optional[List[StructuredRequirement]]:
    """把缓存里的 payload 还原成要求集 —— **对不上就返回 None** ✓ ✓"""
    if not isinstance(payload, list) or not payload:
        return None
    requirements: List[StructuredRequirement] = []
    for item in payload:
        if not isinstance(item, dict):
            return None
        try:
            requirements.append(StructuredRequirement(**item))
        except TypeError:
            return None
    return requirements or None


def _parse_evidences(payload: Any) -> Optional[List[EvidenceBlock]]:
    """把缓存里的 payload 还原成证据集 —— **对不上就返回 None** ✓ ✓"""
    if not isinstance(payload, list) or not payload:
        return None
    evidences: List[EvidenceBlock] = []
    for item in payload:
        if not isinstance(item, dict):
            return None
        try:
            evidences.append(EvidenceBlock(**item))
        except TypeError:
            return None
    return evidences or None


# ---------------------------------------------------------------- 要求集


def load_jd_requirements(
    db: Session,
    jd_hash: str,
) -> Optional[List[StructuredRequirement]]:
    """取缓存里的要求集 —— **对齐前**的 ✓ ✓

    没有缓存、或缓存里的结构对不上现在的字段（老数据 / 结构改过），
    一律当作**没命中** ✓ ✓ ——
    宁可重跑一次模型，也不要拿一份对不上的要求集去算分数 ✓ ✗。
    """
    row = _load(db, KIND_JD_REQUIREMENTS, jd_hash)
    if row is None:
        return None
    return _parse_requirements(row.payload)


def store_jd_requirements(
    db: Session,
    jd_hash: str,
    requirements: Sequence[StructuredRequirement],
) -> None:
    """写要求集 —— **传进来的必须是「对齐前」的** ✓ ✓

    ⚠️ **对齐会改写 `capability` 与 `signals`** ✓ ✓ ——
    已经对齐过的要求项写进来 ⇒ 再对齐时挂靠到别的标签 ⇒ 分数变了 ✓ ✗。
    调用方（编排层）负责在**对齐之前**取快照 ✓ ✓。
    """
    if not requirements:
        return
    _store(db, KIND_JD_REQUIREMENTS, jd_hash, [asdict(r) for r in requirements])


def publish_jd_requirements(
    db: Session,
    jd_hash: str,
    requirements: Sequence[StructuredRequirement],
) -> List[StructuredRequirement]:
    """**发布**这份 JD 的要求集正本，返回**正本** ✓ ✓

    ⚠️ **传进来的必须是「对齐前」的** ✓ ✓ —— 同 `store_jd_requirements` ✓ ✓。

    与 `store_*` 的区别 ✓ ✓：
    - `store_*`：**覆盖写**（离线脚本用来强制刷新缓存）✓ ✓
    - `publish_*`：**先到先得**（生产链路用 ⇒ 并发同 JD 收敛到同一套）✓ ✓

    ⚠️ **调用方必须采用返回值** ✓ ✓ ——
    返回的可能是**别人**的正本 ⇒ 不采用就等于白发布 ✓ ✗
    （`analysis.run_analysis` 的 `requirements_publisher` 钩子负责采用 ✓ ✓）。
    """
    if not requirements:
        return list(requirements)
    canonical = _publish(
        db, KIND_JD_REQUIREMENTS, jd_hash,
        [asdict(r) for r in requirements], _parse_requirements,
    )
    return list(canonical) if canonical else list(requirements)


# ---------------------------------------------------------------- 证据集


def load_resume_evidences(
    db: Session,
    resume_hash: str,
) -> Optional[List[EvidenceBlock]]:
    """取缓存里的证据集 ✓ ✓"""
    row = _load(db, KIND_RESUME_EVIDENCES, resume_hash)
    if row is None:
        return None
    payload = row.payload
    if not isinstance(payload, list) or not payload:
        return None
    evidences: List[EvidenceBlock] = []
    for item in payload:
        if not isinstance(item, dict):
            return None
        try:
            evidences.append(EvidenceBlock(**item))
        except TypeError:
            return None
    return evidences or None


def store_resume_evidences(
    db: Session,
    resume_hash: str,
    evidences: Sequence[EvidenceBlock],
) -> None:
    """写证据集 ✓ ✓"""
    if not evidences:
        return
    _store(db, KIND_RESUME_EVIDENCES, resume_hash, [asdict(e) for e in evidences])


def publish_resume_evidences(
    db: Session,
    resume_hash: str,
    evidences: Sequence[EvidenceBlock],
) -> List[EvidenceBlock]:
    """**发布**这份简历的证据集正本，返回**正本** ✓ ✓

    与 `publish_jd_requirements` 同一个语义 ✓ ✓ —— **先到先得** ✓ ✓。
    """
    if not evidences:
        return list(evidences)
    canonical = _publish(
        db, KIND_RESUME_EVIDENCES, resume_hash,
        [asdict(e) for e in evidences], _parse_evidences,
    )
    return list(canonical) if canonical else list(evidences)
