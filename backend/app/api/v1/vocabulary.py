"""词表治理接口 —— 候选池审核 + 标准标签浏览

PRD §数据表：受控能力词表是评分的事实基础。
管理员要能看到「哪些词进了库、哪些信号挂在它上面」，
否则词表出了错（比如信号派生得不对）没人会发现。

**候选池审核**：抽取阶段挂不上标准标签的能力词进 `tag_candidate_pool`，
等人工决定合并到哪个标准标签、还是新增一条、还是驳回。
"""

import json
from typing import Dict, List, Optional

from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy.orm import Session

from app.core.security import get_current_user
from app.db.database import get_db
from app.models.tag import (
    StandardAbilityTag,
    TagCandidatePool,
    TagSynonym,
)
from app.models.user import User
from app.schemas.vocabulary import (
    CandidateItem,
    CandidateListResponse,
    TagDetailItem,
    TagListResponse,
)

router = APIRouter(prefix="/vocabulary", tags=["词表治理"])


def _require_admin(current_user: User) -> User:
    if current_user.role != "admin":
        raise HTTPException(status_code=403, detail="需要管理员权限")
    return current_user


def _parse_json_array(raw: Optional[str]) -> List[str]:
    if not raw:
        return []
    try:
        data = json.loads(raw)
    except (TypeError, ValueError):
        return []
    return data if isinstance(data, list) else []


@router.get("/tags", response_model=TagListResponse)
async def list_tags(
    family_id: Optional[str] = Query(None),
    keyword: Optional[str] = Query(None),
    limit: int = Query(50, ge=1, le=500),
    offset: int = Query(0, ge=0),
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    """浏览标准能力标签。"""
    _require_admin(current_user)

    q = db.query(StandardAbilityTag)
    if family_id:
        q = q.filter(StandardAbilityTag.family_id == family_id)
    if keyword:
        q = q.filter(StandardAbilityTag.standard_name.like(f"%{keyword}%"))

    total = q.count()
    tags = q.order_by(StandardAbilityTag.family_id, StandardAbilityTag.id).limit(limit).offset(offset).all()

    synonym_map: Dict[int, List[str]] = {}
    tag_ids = [t.id for t in tags]
    if tag_ids:
        for syn in db.query(TagSynonym).filter(TagSynonym.tag_id.in_(tag_ids)).all():
            synonym_map.setdefault(syn.tag_id, []).append(syn.synonym)

    items = [
        TagDetailItem(
            id=t.id,
            standard_name=t.standard_name,
            family_id=t.family_id,
            level1_category=t.level1_category,
            level2_domain=t.level2_domain,
            tag_desc=t.tag_desc,
            required_signals=_parse_json_array(t.required_signals),
            negative_signals=_parse_json_array(t.negative_signals),
            synonyms=sorted(synonym_map.get(t.id, [])),
            enable=bool(t.enable),
        )
        for t in tags
    ]

    families = sorted({
        f for (f,) in db.query(StandardAbilityTag.family_id).distinct().all() if f
    })

    return TagListResponse(items=items, total=total, families=families)


@router.get("/candidates", response_model=CandidateListResponse)
async def list_candidates(
    status: str = Query("pending"),
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    """候选池：抽取阶段挂不上标准标签的能力词。"""
    _require_admin(current_user)

    q = db.query(TagCandidatePool)
    if status:
        q = q.filter(TagCandidatePool.status == status)

    rows = q.order_by(TagCandidatePool.created_at.desc()).all()
    return CandidateListResponse(items=[
        CandidateItem(
            id=c.id,
            tag_name=c.tag_name,
            tag_desc=c.tag_desc,
            category=c.category,
            source_type=c.source_type,
            status=c.status,
            created_at=c.created_at,
        )
        for c in rows
    ])


@router.post("/candidates/{candidate_id}/reject")
async def reject_candidate(
    candidate_id: int,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    """驳回候选词。

    注意：驳回只是把它标成 rejected，**不删**。
    删了就没法追溯「当时为什么会冒出这个词」。
    """
    _require_admin(current_user)

    c = db.query(TagCandidatePool).filter(TagCandidatePool.id == candidate_id).first()
    if c is None:
        raise HTTPException(status_code=404, detail="候选词不存在")

    c.status = "rejected"
    db.commit()
    return {"id": c.id, "status": c.status}


@router.post("/candidates/{candidate_id}/approve")
async def approve_candidate(
    candidate_id: int,
    target_tag_id: int = Query(...),
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    """把候选词合并到某个标准标签。

    合并的做法是**加同义词**，不是改标签名 ——
    标签名是规范名，改了就跟历史快照对不上了。
    """
    _require_admin(current_user)

    c = db.query(TagCandidatePool).filter(TagCandidatePool.id == candidate_id).first()
    if c is None:
        raise HTTPException(status_code=404, detail="候选词不存在")
    if not c.tag_name:
        raise HTTPException(status_code=400, detail="候选词没有名称，无法合并")

    tag = db.query(StandardAbilityTag).filter(StandardAbilityTag.id == target_tag_id).first()
    if tag is None:
        raise HTTPException(status_code=404, detail="目标标签不存在")

    existing = (
        db.query(TagSynonym)
        .filter(TagSynonym.tag_id == tag.id, TagSynonym.synonym == c.tag_name)
        .first()
    )
    if existing is None:
        db.add(TagSynonym(tag_id=tag.id, synonym=c.tag_name))

    c.status = "approved"
    db.commit()
    return {"id": c.id, "status": c.status, "merged_into": tag.standard_name}
