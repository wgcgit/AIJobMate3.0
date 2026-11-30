"""检索层 —— 把「自由文本」映射到受控词表的候选标签

这是 C2 核对识别出的**真正阻塞点**：
V2.0 的词表从来没有进过提示词（`llm.py` 只写「匹配标准能力标签库」却不给库），
模型自由发挥产出标签名，再靠字符串匹配回词表 —— 命中不了就是命中不了。

V3.1 的做法是**两段检索**：
1. **粗筛**：按岗位族（family_id）限定候选范围，族不匹配的直接排除
2. **细排**：族内用「精确名 → 同义词 → 信号命中 → 向量余弦」四级打分

每一级都留下 trace，报告里能看到「这条要求为什么落到这个标签上」。

关键约束：
- 检索失败**不得**静默降级为「全零向量」—— V2.0 那样会让整个检索塌成空结果
- 每个候选必须能说出命中理由
"""

import math
import re
from dataclasses import dataclass, field
from typing import Dict, List, Optional, Sequence, Tuple

# 同义词查表用的归一化：小写 + 去空格
_NORMALIZE = re.compile(r"[\s　]+")


def normalize_text(text: str) -> str:
    """检索用的文本归一：小写、去空白、全角括号转半角、去字面反斜杠。

    去反斜杠是防御性的：建表阶段已经把标准名里的反斜杠洗掉了，
    但模型输出、用户粘贴的 JD 文本都可能带 `Node\\.js` 这种写法。
    """
    if not text:
        return ""
    t = text.lower()
    t = t.replace("（", "(").replace("）", ")")
    t = t.replace("\\", "")
    t = _NORMALIZE.sub("", t)
    return t.strip()


# ---------------------------------------------------------------- 数据结构


@dataclass
class TagEntry:
    """词表条目（内存态，供检索使用）"""
    id: int
    name: str
    family_id: str
    level1: str = ""
    desc: str = ""
    canonical_id: int = 0
    required_signals: List[str] = field(default_factory=list)
    negative_signals: List[str] = field(default_factory=list)
    synonyms: List[str] = field(default_factory=list)
    vector: Optional[List[float]] = None

    # 归一化缓存
    norm_name: str = field(init=False)
    norm_synonyms: List[str] = field(init=False)
    norm_signals: List[str] = field(init=False)

    def __post_init__(self):
        self.norm_name = normalize_text(self.name)
        self.norm_synonyms = [normalize_text(s) for s in self.synonyms if s]
        self.norm_signals = [normalize_text(s) for s in self.required_signals if s]


@dataclass
class Candidate:
    """检索候选"""
    tag_id: int
    tag_name: str
    family_id: str
    score: float = 0.0
    match_type: str = "none"      # exact / synonym / signal / vector
    matched_on: str = ""
    detail: str = ""


@dataclass
class SearchTrace:
    """检索轨迹，写进 Judgement.search_trace，供报告展示与排障"""
    query: str
    family_filter: Optional[str]
    candidates: List[Candidate] = field(default_factory=list)
    total_in_family: int = 0
    total_in_table: int = 0
    fallback_used: bool = False
    notes: List[str] = field(default_factory=list)

    def to_dict(self) -> dict:
        return {
            "query": self.query,
            "family_filter": self.family_filter,
            "total_in_family": self.total_in_family,
            "total_in_table": self.total_in_table,
            "fallback_used": self.fallback_used,
            "notes": self.notes,
            "candidates": [
                {
                    "tag_id": c.tag_id,
                    "tag_name": c.tag_name,
                    "score": round(c.score, 4),
                    "match_type": c.match_type,
                    "matched_on": c.matched_on,
                    "detail": c.detail,
                }
                for c in self.candidates
            ],
        }


# ---------------------------------------------------------------- 相似度


def cosine(a: Sequence[float], b: Sequence[float]) -> float:
    """余弦相似度。任一为空或长度不等时返回 0.0（不抛错、不返回 1.0）。"""
    if not a or not b or len(a) != len(b):
        return 0.0
    dot = sum(x * y for x, y in zip(a, b))
    na = math.sqrt(sum(x * x for x in a))
    nb = math.sqrt(sum(y * y for y in b))
    if na == 0 or nb == 0:
        return 0.0
    return dot / (na * nb)


# ---------------------------------------------------------------- 索引


class VocabularyIndex:
    """词表索引。载入全部条目到内存，按需检索。

    规模是 1346 条 / 45 族，内存索引完全够用，不必上向量库。
    """

    def __init__(self, entries: Sequence[TagEntry]):
        self.entries: List[TagEntry] = list(entries)
        self.by_id: Dict[int, TagEntry] = {e.id: e for e in self.entries}
        self.by_family: Dict[str, List[TagEntry]] = {}
        for e in self.entries:
            self.by_family.setdefault(e.family_id, []).append(e)
        # 同义词 → 条目（一个同义词可能对应多个条目）
        self.synonym_map: Dict[str, List[TagEntry]] = {}
        for e in self.entries:
            for s in e.norm_synonyms:
                self.synonym_map.setdefault(s, []).append(e)
        self.by_name: Dict[str, List[TagEntry]] = {}
        for e in self.entries:
            self.by_name.setdefault(e.norm_name, []).append(e)

    def __len__(self) -> int:
        return len(self.entries)

    @property
    def families(self) -> List[str]:
        return sorted(self.by_family)

    # ------------------------------------------------------------ 检索

    def search(
        self,
        query: str,
        family: Optional[str] = None,
        top_k: int = 8,
        vector: Optional[List[float]] = None,
        min_score: float = 0.30,
    ) -> Tuple[List[Candidate], SearchTrace]:
        """检索候选标签。

        四级打分，同一标签取最高分：
        - exact  : 标准名精确匹配        1.00
        - synonym: 同义词精确匹配        0.95
        - signal : 证据信号命中          0.60 + 0.1 × 命中数
        - vector : 向量余弦              cosine 值

        family 给定时只在族内检索；族内无命中时**回退全表**并在 trace 里标注，
        但回退结果不得低于同级的族内结果排序 —— 回退是补充，不是替换。
        """
        nq = normalize_text(query)
        trace = SearchTrace(
            query=query,
            family_filter=family,
            total_in_table=len(self.entries),
        )

        pool = self.by_family.get(family, []) if family else self.entries
        trace.total_in_family = len(pool)

        scored = self._score_pool(nq, pool, vector)
        if not scored and family:
            # 族内检索为空 → 回退全表，但明确标注
            trace.fallback_used = True
            trace.notes.append(f"岗位族「{family}」内无命中，回退全表检索")
            scored = self._score_pool(nq, self.entries, vector)
            pool = self.entries

        scored.sort(key=lambda c: (-c.score, c.tag_id))
        top = scored[:top_k]
        trace.candidates = top
        if not top:
            trace.notes.append("全表检索无命中 —— 该要求将不挂靠任何标准标签")
        return top, trace

    def _score_pool(
        self,
        nq: str,
        pool: Sequence[TagEntry],
        vector: Optional[List[float]],
    ) -> List[Candidate]:
        """在给定候选池内打分"""
        best: Dict[int, Candidate] = {}

        def offer(c: Candidate):
            cur = best.get(c.tag_id)
            if cur is None or c.score > cur.score:
                best[c.tag_id] = c

        for e in pool:
            # exact
            if nq and nq == e.norm_name:
                offer(Candidate(e.id, e.name, e.family_id, 1.00, "exact", e.name,
                                "标准名精确匹配"))
            # synonym
            if nq and nq in e.norm_synonyms:
                offer(Candidate(e.id, e.name, e.family_id, 0.95, "synonym", nq,
                                "同义词精确匹配"))
            # signal：查询串包含信号短语，或信号短语包含查询串
            if nq:
                hits = []
                for sig in e.norm_signals:
                    if not sig:
                        continue
                    if sig in nq or (len(nq) >= 2 and nq in sig):
                        hits.append(sig)
                if hits:
                    score = min(0.95, 0.60 + 0.10 * len(hits))
                    offer(Candidate(e.id, e.name, e.family_id, score, "signal",
                                    hits[0], f"证据信号命中 {len(hits)} 条：{'、'.join(hits[:3])}"))
            # vector
            if vector is not None and e.vector:
                sim = cosine(vector, e.vector)
                if sim > 0:
                    offer(Candidate(e.id, e.name, e.family_id, sim, "vector", "",
                                    f"向量余弦 {sim:.3f}"))

        out = [c for c in best.values() if c.score >= 0.0]
        return out

    # ------------------------------------------------------------ 按名反查

    def by_name_exact(self, name: str, family: Optional[str] = None) -> List[TagEntry]:
        """按标准名精确反查。同名跨域时用 family 消歧。"""
        entries = self.by_name.get(normalize_text(name), [])
        if family:
            entries = [e for e in entries if e.family_id == family]
        return entries

    def by_synonym_exact(self, syn: str, family: Optional[str] = None) -> List[TagEntry]:
        """按同义词精确反查。"""
        entries = self.synonym_map.get(normalize_text(syn), [])
        if family:
            entries = [e for e in entries if e.family_id == family]
        return entries

    def resolve(self, name: str, family: Optional[str] = None) -> List[TagEntry]:
        """名称反查：先精确名，后同义词。"""
        hits = self.by_name_exact(name, family)
        if hits:
            return hits
        return self.by_synonym_exact(name, family)
