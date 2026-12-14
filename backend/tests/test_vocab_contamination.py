"""词表**内容串味**的护栏 —— R-A 语义那一半 ✓ ✓

## 为什么要有这个文件 ✓ ✓

机械清理（`test_vocab_over_general_signals.py`）只管**信号**这一层：
`性能优化` 被 11 个标签共享 ⇒ 从 `required_signals` 里剔掉 ✓ ✓
⇒ **但它当时还留在 `tag_desc` 里** ✓ ✗ ⇒ ⇒ **同义词表照样会带上它** ✓ ✗
（`derive_aliases` 的中文兜底走 `SIGNAL_SPLIT` 切描述 ⇒ 描述里有什么，同义词里就有什么 ✓ ✓）
⇒ ⇒ **检索照样能靠「性能优化」命中「正则表达式」** ✓ ✗
⇒ ⇒ **R03「优化核心链路性能」错挂的推手还在** ✓ ✗。

⚠️ **2026-12-03 的真缺陷就是这个** ✓ ✓ ⇒ 根因修在**描述**上 ✓ ✓
（`性能优化` → `贪婪匹配`）⇒ **护栏钉在描述 + 同义词两个出口上** ✓ ✓。

## 这条护栏钉住什么 ✓ ✓

1. **描述**里不许再挂别的能力的核心词 ✓ ✓
2. **同义词表**里不许再出现那个词 ✓ ✓（这是**真正漏的那条路** ✓ ✓）
3. 提交版 `seed_vocabulary.sql` / `seed_synonyms_v31.sql` 与 seed 源**一致** ✓ ✓
   （重新生成 ⇒ 只该差这次改的那一行 ✓ ✓）

## 变异复现 ✓ ✓

① 把 `seed_standard_tags.sql` 里正则表达式的描述改回 `…、性能优化`
   ⇒ `test_desc_has_no_foreign_core_word` **红** ✓ ✗
   ⇒ `test_synonyms_have_no_foreign_core_word` **红** ✓ ✗
   ⇒ `test_generated_synonyms_sql_is_committed` **红** ✓ ✗
② 只改描述、**忘了重生成同义词种子** ⇒ `test_generated_synonyms_sql_is_committed` **红** ✓ ✗
③ 只改词表内容、**忘了重生成词表种子** ⇒ `test_generated_vocab_sql_is_committed` **红** ✓ ✗
   （词表出口 2026-12-14 起也是**全内容逐字节比对**，不再只比 INSERT 条数 ✓ ✓）
"""

import os
import re
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from app.data.build_vocabulary import (  # noqa: E402
    DEFAULT_OVERRIDES_PATH,
    apply_signal_overrides,
    build_synonyms_sql,
    build_vocabulary_sql,
    clean_rows,
    derive_all_signals,
    derive_aliases,
    load_signal_overrides,
    parse_seed_sql,
)

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SEED = os.path.join(ROOT, "seed", "seed_standard_tags.sql")
SEED_VOCAB = os.path.join(ROOT, "seed", "seed_vocabulary.sql")
SEED_SYN = os.path.join(ROOT, "seed", "seed_synonyms_v31.sql")

# ⚠️ **别的能力的核心词，不许出现在这条描述里** ✓ ✓
# `性能优化` 属于「SQL性能优化 / 前端性能优化 / 系统性能调优」那一族 ✓ ✓
FOREIGN_CORE_WORD = "性能优化"
TARGET_NAME = "正则表达式"
# 正则自己的概念 ⇒ 换成它之后仍是一个有效的信号 ✓ ✓
REPLACEMENT = "贪婪匹配"


def _rows():
    return clean_rows(parse_seed_sql(SEED))


def _target(rows):
    return next(r for r in rows if r["name"] == TARGET_NAME)


class TestDescHasNoForeignCoreWord:
    """**根因在描述上** ⇒ 钉死它 ✓ ✓"""

    def test_desc_has_no_foreign_core_word(self):
        rows = _rows()
        desc = _target(rows)["desc"]
        assert FOREIGN_CORE_WORD not in desc, \
            f"「{TARGET_NAME}」的描述又挂了别的能力的核心词：{desc}"
        assert REPLACEMENT in desc, \
            f"「{TARGET_NAME}」的描述该有它自己的概念：{REPLACEMENT}"


class TestSynonymsHaveNoForeignCoreWord:
    """**同义词是真正漏的那条路** ✓ ✓

    ⚠️ 机械清理只管 `required_signals` ⇒ **描述 → 同义词这条路径没人管** ✓ ✗
    ⇒ ⇒ 词表刚修好的时候，**同义词表里还留着那个词** ✓ ✗
    ⇒ ⇒ 检索照样命中 ⇒ **等于没修** ✓ ✗
    ⇒ ⇒ 这一节就是钉那条路的 ✓ ✓。
    """

    def test_synonyms_have_no_foreign_core_word(self):
        rows = _rows()
        rid = _target(rows)["id"]
        aliases = derive_aliases(_target(rows))
        assert FOREIGN_CORE_WORD not in [a.lower() for a in aliases], \
            f"「{TARGET_NAME}」的同义词里还有别的能力的词：{aliases}"
        assert rid > 0

    def test_required_signals_have_no_foreign_core_word(self):
        rows = _rows()
        rid = _target(rows)["id"]
        kept, _ = derive_all_signals(rows)
        assert FOREIGN_CORE_WORD not in kept[rid]


class TestGeneratedSeedIsCommitted:
    """**提交版的种子必须与 seed 源一致** ✓ ✓

    ⚠️ 改了 seed 源却忘了重生成 ⇒ **库里的词表和仓库里的不一致** ✓ ✗
    ⇒ ⇒ 谁按仓库重跑一次谁就炸 ✓ ✗
    ⇒ ⇒ 这里钉住「重生成的结果 == 提交版」✓ ✓
    """

    def test_generated_synonyms_sql_is_committed(self):
        rows = _rows()
        sql, _, _ = build_synonyms_sql(rows)
        committed = open(SEED_SYN, encoding="utf-8").read()
        # ⚠️ **只查目标标签那一行** ✓ ✓ ——
        # 「性能优化」作为**它自己那条标签**的同义词是**正当的** ✓ ✓
        # ⇒ 全表扫会把那些正当行也当成缺陷 ⇒ 断言必须限定在 tag_id 上 ✓ ✓
        rid = _target(rows)["id"]
        bad = re.findall(rf"VALUES \({rid}, '{FOREIGN_CORE_WORD}'\);", committed)
        assert not bad, \
            f"提交的同义词种子里，tag {rid} 还有「{FOREIGN_CORE_WORD}」⇒ 描述改了但同义词没重生成 ✓ ✗"
        # ⚠️ **比实际内容，不只比行数** ✓ ✓ ——
        # 只比行数的话，**「改了一个词、忘了重生成」这种变异能溜过去** ✓ ✗
        # （行数不变 ⇒ 数量对得上 ⇒ 断言照样绿 ✓ ✗）
        def _pairs(text: str):
            return set(re.findall(r"VALUES \((\d+), '([^']*)'\);", text))

        gen_pairs = _pairs(sql)
        com_pairs = _pairs(committed)
        assert gen_pairs == com_pairs, (
            "提交的同义词种子与重新生成的不一致 ⇒ 忘了重生成 ✓ ✗"
            f"（多出 {sorted(com_pairs - gen_pairs)[:3]}，"
            f"少了 {sorted(gen_pairs - com_pairs)[:3]}）"
        )

    def test_generated_vocab_sql_is_committed(self):
        rows = _rows()
        kept, _ = derive_all_signals(rows)
        # ⚠️ 必须套用**信号覆盖层**（生产管线 `main()` 的同一条路径）——
        # 提交版种子是 `tag_signal_overrides.json` 之后的产物，
        # 只派生不覆盖的话，逐字节比对必红 ⇒ 那是测试自己少走一步，不是种子漂了。
        kept, _ = apply_signal_overrides(
            kept, rows, load_signal_overrides(DEFAULT_OVERRIDES_PATH))
        sql = build_vocabulary_sql(rows, kept)
        committed = open(SEED_VOCAB, encoding="utf-8").read()
        # ⚠️ **全内容比对（逐字节），不只比 INSERT 条数** ✓ ✓ ——
        # 只比条数的话，**「改一个词、忘了重生成」这种变异能溜过去** ✓ ✗
        # （行数不变 ⇒ 数量对得上 ⇒ 断言照样绿 ✓ ✗）
        # ⇒ 同义词出口已是全对集比对，词表出口升成同款 ✓ ✓
        assert sql == committed, \
            "提交的词表种子与重新生成的不一致 ⇒ 忘了重生成 ✓ ✗"

    def test_committed_vocab_has_no_foreign_core_word_for_target(self):
        """**提交版词表里，正则表达式那一行不许带 `性能优化`** ✓ ✓"""
        content = open(SEED_VOCAB, encoding="utf-8").read()
        rows = _rows()
        rid = _target(rows)["id"]
        for line in content.splitlines():
            if line.startswith(f"({rid},") or f"VALUES ({rid}," in line:
                assert FOREIGN_CORE_WORD not in line, \
                    f"提交的词表里 tag {rid} 那一行还有「性能优化」：{line}"


if __name__ == "__main__":
    import pytest
    sys.exit(pytest.main([__file__, "-v"]))
