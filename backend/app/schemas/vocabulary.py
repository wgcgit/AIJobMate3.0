"""词表治理接口的出入参"""

from datetime import datetime
from typing import List, Optional

from pydantic import BaseModel


class TagDetailItem(BaseModel):
    id: int
    standard_name: Optional[str] = None
    family_id: Optional[str] = None
    level1_category: Optional[str] = None
    level2_domain: Optional[str] = None
    tag_desc: Optional[str] = None
    required_signals: List[str] = []
    negative_signals: List[str] = []
    synonyms: List[str] = []
    enable: bool = True


class TagListResponse(BaseModel):
    items: List[TagDetailItem] = []
    total: int = 0
    families: List[str] = []


class CandidateItem(BaseModel):
    id: int
    tag_name: Optional[str] = None
    tag_desc: Optional[str] = None
    category: Optional[str] = None
    source_type: Optional[str] = None
    status: Optional[str] = None
    created_at: Optional[datetime] = None


class CandidateListResponse(BaseModel):
    items: List[CandidateItem] = []
