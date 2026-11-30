"""词表构建的回归测试 —— 锁住 C2 核对结论里的关键不变量

这些断言对应 V2.0 的实际缺陷，重构后必须永久不复发。
"""

import os
import sys
import collections

import pytest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from app.data.build_vocabulary import (  # noqa: E402
    clean_rows,
    derive_aliases,
    derive_signals,
    parse_seed_sql,
)

# ⚠️ **词表种子必须在仓库里** ✓ ✓
#
# → 之前这里写死了**本机的绝对路径** ✓ ✗
#   `D:/Software/ClaudeCodeProject/AIJobMate2.0/backend/seed_standard_tags.sql`
# → 本机跑得过去 ✓ ✗（那个目录就在硬盘上 ✓ ✓）
# → **CI 上没有那个目录** ✗ → `FileNotFoundError` ✓ ✗ → **CI 第一次跑就红了** ✓ ✗
#
# → 现在这份种子**收进本仓库** ✓ ✓（`backend/seed/seed_standard_tags.sql` ✓ ✓）
#   → **谁 clone 下来都能跑** ✓ ✓ → CI 也能跑 ✓ ✓
#   → 而且 V3.1 那份词表**就是从它派生出来的** ✓ ✓ → 来源留在仓库里 ✓ ✓
#     （不然词表的源头是**另一个仓库的某个文件** ✗ → 追溯不了 ✓ ✗）
#
# → 保留环境变量口子 ✓ ✓ —— 想换源的时候能换 ✓ ✓
_REPO_SEED = os.path.join(
    os.path.dirname(os.path.dirname(os.path.abspath(__file__))),
    "seed",
    "seed_standard_tags.sql",
)

SEED = os.environ.get("AIJM_V20_SEED", _REPO_SEED)

pytestmark = pytest.mark.skipif(
    not os.path.exists(SEED), reason=f"找不到 V2.0 种子词表：{SEED}"
)


@pytest.fixture(scope="module")
def rows():
    return clean_rows(parse_seed_sql(SEED))


# ---------------------------------------------------------------- 反斜杠归一


class TestBackslashNormalization:
    def test_no_backslash_remains_in_names(self, rows):
        """14 条名字带字面反斜杠，精确匹配永不相等 —— 归一后必须为零。"""
        bad = [r["name"] for r in rows if "\\" in r["name"]]
        assert bad == []

    def test_no_backslash_remains_in_desc(self, rows):
        bad = [r["name"] for r in rows if "\\" in (r["desc"] or "")]
        assert bad == []

    def test_specific_known_names_are_normalized(self, rows):
        """核对文档里点名的几个。"""
        names = {r["name"] for r in rows}
        assert "Node.js后端开发" in names
        assert "CSS-in-JS方案" in names
        assert "C#/.NET后端开发" in names


# ---------------------------------------------------------------- 岗位族


class TestFamilies:
    def test_family_count(self, rows):
        """45 个二级领域就是 45 个岗位族。"""
        fams = {r["dom"] for r in rows}
        assert len(fams) == 45

    def test_family_id_matches_domain(self, rows):
        for r in rows:
            assert r["dom"] == r["family_id"]

    def test_every_family_has_entries(self, rows):
        counts = collections.Counter(r["dom"] for r in rows)
        assert min(counts.values()) > 0
        assert max(counts.values()) < 200


# ---------------------------------------------------------------- canonical_id


class TestCanonicalId:
    def test_duplicate_names_share_one_canonical(self, rows):
        """74 组同名跨域条目必须指向同一个规范条目。"""
        by_name = collections.defaultdict(list)
        for r in rows:
            by_name[r["name"]].append(r)
        dups = {k: v for k, v in by_name.items() if len(v) > 1}
        assert len(dups) == 74
        for name, group in dups.items():
            cids = {r["canonical_id"] for r in group}
            assert len(cids) == 1, f"{name} 的 canonical_id 不唯一：{cids}"

    def test_canonical_id_points_to_a_real_row(self, rows):
        ids = {r["id"] for r in rows}
        for r in rows:
            assert r["canonical_id"] in ids

    def test_canonical_is_self_for_unique_names(self, rows):
        by_name = collections.defaultdict(list)
        for r in rows:
            by_name[r["name"]].append(r)
        for name, group in by_name.items():
            if len(group) == 1:
                assert group[0]["canonical_id"] == group[0]["id"]


# ---------------------------------------------------------------- 信号派生


class TestSignalDerivation:
    def test_most_entries_yield_at_least_two_signals(self, rows):
        counts = [len(derive_signals(r["desc"])) for r in rows]
        ge2 = sum(1 for c in counts if c >= 2)
        assert ge2 / len(rows) >= 0.99

    def test_signals_are_non_empty_and_short(self, rows):
        for r in rows:
            for s in derive_signals(r["desc"]):
                assert s
                assert len(s) <= 30

    def test_no_duplicate_signals_within_an_entry(self, rows):
        for r in rows:
            sigs = derive_signals(r["desc"])
            assert len(sigs) == len(set(sigs))


# ---------------------------------------------------------------- 别名派生


class TestAliasDerivation:
    def test_every_entry_yields_at_least_one_alias(self, rows):
        missing = [r["name"] for r in rows if not derive_aliases(r)]
        assert missing == []

    def test_aliases_are_lowercased(self, rows):
        for r in rows:
            for a in derive_aliases(r):
                assert a == a.lower()

    def test_alias_is_never_the_name_itself(self, rows):
        """名字本身不作为别名 —— 检索时按标准名精确匹配即可。"""
        for r in rows:
            for a in derive_aliases(r):
                assert a != r["name"].lower()

    def test_technical_tokens_are_extracted(self, rows):
        by_name = {r["name"]: r for r in rows}
        r = by_name["FastAPI开发"]
        aliases = derive_aliases(r)
        assert "fastapi" in aliases

    def test_chinese_soft_skill_uses_desc_fragments(self, rows):
        """软技能条目没有拉丁 token，改用 desc 的信号短语当别名。

        注意按 (族, 名) 定位：`领导力` 在「软技能」与「领导力」两个族里各有一条，
        desc 不同 —— 这正是必须按行建模的原因。
        """
        r = next(x for x in rows if x["name"] == "领导力" and x["dom"] == "软技能")
        aliases = derive_aliases(r)
        assert "团队引领" in aliases
        assert "目标感召" in aliases

    def test_generic_tokens_are_excluded(self, rows):
        """'api'/'web' 这类通用词会污染检索，必须剔除。"""
        for r in rows:
            for a in derive_aliases(r):
                assert a not in {"api", "web", "io", "ai", "ml"}

    def test_aliases_are_unique_within_an_entry(self, rows):
        for r in rows:
            aliases = derive_aliases(r)
            assert len(aliases) == len(set(aliases))

    def test_same_name_in_different_families_gets_family_specific_aliases(self, rows):
        """`抗压能力` 横跨 9 个族，各族 desc 不同，别名必须按行派生。

        这是 V2.0 用 `WHERE standard_name='X'` 写同义词时必然搞错的地方。
        """
        anti = [r for r in rows if r["name"] == "抗压能力"]
        assert len(anti) >= 9
        alias_sets = {tuple(derive_aliases(r)) for r in anti}
        assert len(alias_sets) > 1, "不同族的同名条目派生出了完全相同的别名"


# ---------------------------------------------------------------- 规模


class TestScale:
    def test_entry_count(self, rows):
        assert len(rows) == 1346

    def test_unique_name_count(self, rows):
        assert len({r["name"] for r in rows}) == 1216

    def test_ids_are_dense_and_unique(self, rows):
        ids = sorted(r["id"] for r in rows)
        assert ids == list(range(1, len(rows) + 1))
