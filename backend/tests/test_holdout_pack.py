"""留出集标注包（`docs/V3.2-留出集-标注包.md`）—— **自包含标注包**的回归测试 ✓✓

## 这份包是什么 ✓✓

主理人一句话的要求：「**和前面标注 50 个一样，给我一个 Markdown 文档**，
里面包含**标注说明 + 所有的样本 + 标注结果 Markdown 文档的格式定义**」✓✓
⇒ 对应「门槛 1 · 50 组标注包」的同款结构：

| 段 | 内容 |
|---|---|
| §1 | 标注规范（四档定义 / 盲标红线 / 把握度与诚实标记 / 盲标声明）✓✓ |
| §2 | **标注结果 Markdown 文档的格式定义**（表格列 + JSON 字段 + 合格标准）✓✓ |
| §3 | 标注结果模板（81 行，复制整段填写）✓✓ |
| §4 | **全部 81 组样本**（每组：JD 全文 + 简历全文）✓✓

⚠️ 这份包是**给标注员看的** ⇒ 它里面**绝不能**出现产品侧的东西
（分数 / 档位 / 逐条要求表 / 产品判定附录）⇒ 否则破盲 ⇒
看过就必须填 `seen_score=true` ⇒ **纯盲子集清零** ⇒ 留出集白标 ✓✗
"""

import io
import json
import os
import re
import subprocess
import sys

import pytest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))   # backend/
REPO = os.path.dirname(ROOT)                                        # 仓库根
sys.path.insert(0, ROOT)
sys.path.insert(0, os.path.join(ROOT, "exp"))

PACK = os.path.join(REPO, "docs", "V3.2-留出集-标注包.md")
MANIFEST = os.path.join(ROOT, "exp", "samples", "manifest_holdout81.json")
SAMPLES = os.path.join(ROOT, "exp", "samples")

import merge_holdout_labels as M  # noqa: E402


@pytest.fixture(scope="module")
def pack() -> str:
    assert os.path.exists(PACK), f"标注包不见了：{PACK}"
    return io.open(PACK, encoding="utf-8").read()


@pytest.fixture(scope="module")
def manifest() -> dict:
    return json.load(io.open(MANIFEST, encoding="utf-8"))


class TestStructure:
    """**结构与 50 组那版同规格** ✓✓"""

    def test_has_four_sections(self, pack):
        for h in ("## §1 标注规范", "## §2 文件2（你的标注结果）格式定义",
                  "## §3 文件2 模板（复制以下整段，逐行填写）",
                  "## §4 标注材料：81 组 JD 与简历原文"):
            assert h in pack, f"缺小节：{h}"

    def test_section2_defines_the_markdown_format(self, pack):
        """**§2 必须把「标注结果 Markdown 文档」的格式说清楚** ✓✓

        ⚠️ 主理人点名要的就是这一段 ⇒ 少列/少取值说明 = 没交差 ✓ ✗
        """
        sec2 = pack.split("## §2 ")[1].split("## §3 ")[0]
        for col in ("组名", "档位", "把握", "见过产品分", "一句话理由"):
            assert col in sec2, f"§2 没定义这一列：{col}"
        assert "留出_01" in sec2 and "留出_81" in sec2, \
            "§2 没说清组名范围"
        assert "合格标准" in sec2, "§2 缺合格标准"

    def test_template_has_every_group(self, pack, manifest):
        """**§3 模板 81 行组名齐全** ✓✓"""
        sec3 = pack.split("## §3 ")[1].split("## §4 ")[0]
        for it in manifest["inputs"]:
            assert f"| {it['name']} |" in sec3, f"模板里少了：{it['name']}"

    def test_all_groups_present_in_material(self, pack, manifest):
        for it in manifest["inputs"]:
            assert f"### {it['name']}" in pack, f"§4 里少了这组：{it['name']}"


class TestBlindness:
    """**包里不许有产品侧的东西** ✓✓"""

    @pytest.mark.parametrize("bad", ["定稿分", "现制分", "req_code",
                                     "coverage", "覆盖度 =", "逐条判定附录",
                                     "product_score"])
    def test_no_product_side_content(self, pack, bad):
        assert bad not in pack, f"包里混进了产品侧内容：{bad}"

    def test_no_judgement_appendix_table(self, pack):
        assert "可选附录" not in pack, "包里有产品判定附录 ⇒ 破盲 ⚠️"
        assert "满足程度" not in pack, "包里有产品逐要求判定 ⇒ 破盲 ⚠️"


class TestMaterialMatchesSource:
    """**§4 的 JD/简历 = 源文件全文（不许截断）** ✓✓

    ⚠️ 截断了 ⇒ 标注员判的是**半份材料** ⇒ 标注全废 ✓ ✗
    """

    def _blocks(self, pack):
        """抓出每组的 ```text 块（JD 在前、简历在后）✓✓"""
        out = {}
        cur = None
        buf, mode = [], None
        for line in pack.splitlines():
            m = re.match(r"^### (留出_\d+)$", line.strip())
            if m:
                cur, buf, mode = m.group(1), [], None
                continue
            if cur and line.strip() == "```text":
                mode = "on"
                buf = []
                continue
            if cur and mode == "on" and line.strip() == "```":
                out.setdefault(cur, []).append("\n".join(buf).strip())
                mode = "off"
                continue
            if cur and mode == "on":
                buf.append(line)
        return out

    def test_texts_are_complete(self, pack, manifest):
        blocks = self._blocks(pack)
        assert len(blocks) == len(manifest["inputs"]), \
            f"抓到的组数不对：{len(blocks)}"
        for it in manifest["inputs"]:
            texts = blocks.get(it["name"], [])
            assert len(texts) == 2, \
                f"{it['name']} 的 JD/简历块数不对：{len(texts)}"
            jd = io.open(os.path.join(SAMPLES, it["jd"]), encoding="utf-8").read().strip()
            cv = io.open(os.path.join(SAMPLES, it["resume"]), encoding="utf-8").read().strip()
            assert texts[0] == jd, f"{it['name']} 的 JD 与源文件不一致（截断或改写）"
            assert texts[1] == cv, f"{it['name']} 的简历与源文件不一致（截断或改写）"


class TestTemplateIsConsumable:
    """**§3 模板 = 合并脚本吃得下的形状** ✓✓

    ⚠️ 这条链路是**唯一**挡住「对外承诺数值」的闸门 ⇒ 模板与脚本对不上 = 闸门废 ✓ ✗
    """

    def _template_rows(self, pack):
        sec3 = pack.split("## §3 ")[1].split("## §4 ")[0]
        block = re.search(r"```markdown\n(.*?)\n```", sec3, re.S)
        assert block, "§3 里找不到模板代码块"
        return block.group(1)

    def test_template_parses(self, pack):
        rows = M.parse_markdown_submission(self._template_rows(pack))
        assert len(rows) == 81, f"模板解析出 {len(rows)} 行（应 81）"
        assert all(not r["band"] for r in rows), "模板里的档位不该是填好的"

    def test_filled_template_merges(self, pack, tmp_path):
        """**把模板填满 ⇒ 合并脚本 exit 0** ✓✓（端到端）"""
        filled = []
        for line in self._template_rows(pack).splitlines():
            if line.startswith("| 留出_"):
                name = line.split("|")[1].strip()
                filled.append(f"| {name} | 良好 | medium | false | 理由 |")
            else:
                filled.append(line)
        p = tmp_path / "filled.md"
        p.write_text("\n".join(filled) + "\n", encoding="utf-8")
        _, rows = M.load_submission(str(p))
        assert len(rows) == 81
        assert all(r["band"] == "良好" for r in rows)


if __name__ == "__main__":
    sys.exit(pytest.main([__file__, "-v"]))
