"""盲标合并脚本（`exp/merge_holdout_labels.py`）的**表格交付路径**回归测试 ✓ ✓

## 为什么要有这条 ✓ ✓

2026-12-15 夜手工验派发链路时发现一个**真 bug** ✓✗：

* 派发说明写的是「**把填好的结果模板整段发回来**」（标注员交回**整份**文件）✓✓
* 而合并脚本的 Markdown 解析器**把整份文件的每一张表都读了一遍** ⇒
  - §1 是 A 的表（填好了）✓✓
  - §2 是 B 的表（**留白**）⇒ 读到空档位 ⇒ **在第一行就报错**：
    「!! 留出_01 的档位非法：''」⇒ ⚠️ 而 留出_01 在 §1 里**是填好的** ⇒ 报错信息还会**误导人** ✓✗
  - §3 是**合并表**（列都不一样：A 档位 / B 档位 / …）⇒ 主理人填好后会被
    **同名后写覆盖** §1/§2 的行 ⇒ **静默串数据** ✓✗
* ⇒ 也就是说：**按文档说的那样交，工具直接不认** ✓✗ ⇒ 而这一步是**唯一**挡住
  「对外承诺数值」的闸门 ⇒ 工具坏在这 ⇒ 闸门形同虚设 ✓✗

## 这条测试守什么 ✓ ✓

1. **只读提交小节**（§1 / §2）⇒ §3 合并表 / §4 裁决 / §5 汇总 一律不读 ✓✓
2. **空行 = 没填** ⇒ 跳过（缺组由 `--expect` 那道闸去抓，**不吞**）✓✓
3. **一份里混了两节**（A 和 B 填在同一份文件里）⇒ **停下报错**，不静默取后写的那节 ✓✓
4. **同名组出现两次且档位不同** ⇒ 停下报错 ✓✓
5. **裸表**（只贴一张表回来、没有小节标题）⇒ 照样认 ✓✓
6. **退出码**：数据不对 = **2**（与派发说明写的一致）✓✓

⚠️ **不碰判据**（`exp/holdout_eval.py::CRITERIA` 一个字没动）✓✓
"""

import os
import sys

import pytest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
sys.path.insert(0, os.path.join(ROOT, "exp"))

import merge_holdout_labels as M  # noqa: E402

NAMES = ["留出_01", "留出_02", "留出_03"]


def _template(s1=None, s2=None, s3=None):
    """造一份「结果模板」形状的文件 ✓✓ —— 三个小节各一张表 ✓✓

    * `s1` / `s2` / `s3` = 该小节每组的档位（`None` ⇒ 留白）✓✓
    """
    def rows(bands, header):
        out = [header, "|---|---|---|---|---|"]
        for i, name in enumerate(NAMES):
            band = bands[i] if bands else ""
            out.append(f"| {name} | {band} | high | 否 | 理由{i} |")
        return out

    lines = ["# 结果模板", ""]
    lines += ["## §1 标注员 A 的提交", ""]
    lines += rows(s1, "| 组名 | 档位 | 把握 | 见过产品分 | 一句话理由 |")
    lines += ["", "## §2 标注员 B 的提交", ""]
    lines += rows(s2, "| 组名 | 档位 | 把握 | 见过产品分 | 一句话理由 |")
    lines += ["", "## §3 合并表（共识/分歧裁决）", ""]
    lines += ["| 组名 | A 档位 | B 档位 | 档位 | 把握 | 见过产品分 | 一句话理由 |",
              "|---|---|---|---|---|---|---|"]
    for i, name in enumerate(NAMES):
        band = s3[i] if s3 else ""
        lines.append(f"| {name} | {band} | {band} | {band} | high | 否 | 合并理由 |")
    lines += ["", "## §4 裁决记录（只填分歧组）", ""]
    lines += ["", "## §5 汇总（复核时填）", ""]
    return "\n".join(lines) + "\n"


def _write(tmp_path, name, text):
    p = tmp_path / name
    p.write_text(text, encoding="utf-8")
    return str(p)


# ---------------------------------------------------------------- 只读提交小节

def test_reads_only_section_1_when_others_blank(tmp_path):
    """A 只填 §1、§2 与 §3 留白 ⇒ **只读到 §1 的 3 组** ✓✓"""
    who, rows = M.load_submission(_write(
        tmp_path, "A.md", _template(s1=["优秀", "良好", "一般"])))
    assert [r["name"] for r in rows] == NAMES
    assert [r["band"] for r in rows] == ["优秀", "良好", "一般"]
    assert all(r["section"] == 1 for r in rows)


def test_reads_only_section_2(tmp_path):
    """B 只填 §2 ⇒ 读到的是 §2 的行（不是 §1 的留白）✓✓"""
    _, rows = M.load_submission(_write(
        tmp_path, "B.md", _template(s2=["一般", "良好", "优秀"])))
    assert [r["band"] for r in rows] == ["一般", "良好", "优秀"]
    assert all(r["section"] == 2 for r in rows)


def test_section_3_does_not_override_section_1(tmp_path):
    """**§3 填好也不许覆盖 §1** ✓✓（以前是同名后写覆盖 ⇒ 静默串数据）✓✓"""
    _, only1 = M.load_submission(_write(
        tmp_path, "A.md", _template(s1=["优秀", "良好", "一般"])))
    _, with3 = M.load_submission(_write(
        tmp_path, "A3.md", _template(s1=["优秀", "良好", "一般"],
                                     s3=["不匹配", "不匹配", "不匹配"])))
    assert [r["band"] for r in with3] == [r["band"] for r in only1]


def test_blank_rows_are_skipped_not_fatal(tmp_path):
    """**空行 = 没填** ⇒ 跳过（不是报错）✓✓ ⇒ 缺组交给 `--expect` 那道闸 ✓✓"""
    _, rows = M.load_submission(_write(
        tmp_path, "A.md", _template(s1=["优秀", "", "一般"])))
    assert [r["name"] for r in rows] == ["留出_01", "留出_03"]


# ------------------------------------------------- JSON 交付路径（**工具导出**那条）

## 2026-12-15 深夜又抓到一个真 bug ✓ ✗
##
## 派发说明里**首推**的交付方式就是「HTML 工具导出 JSON」✓✓
## ⇒ 而工具**永远导出全部 81 行**，没标的那几行 `band` 是**空字符串** ✓✓
## ⇒ 合并脚本的 JSON 路径**没有**像表格路径那样「空档位 = 没填 ⇒ 跳过」✓✗
## ⇒ 于��标注员**一交就被打回**，而且报的是：
## 「!! 留出_02 的档位非法：''」⇒ **完全误导**（他标的是 留出_01 啊）✓ ✗
## ⇒ 这条链路是**唯一**挡住「对外承诺数值」的闸门 ⇒ 闸门坏在这儿 = 形同虚设 ✓ ✗


def _tool_export(bands, seen=None):
    """**HTML 工具导出的形状** ✓✓ —— 全部组都在，没标的 `band` 是空串 ✓✓"""
    import json as _json
    rows = []
    for i, name in enumerate(NAMES):
        band = bands[i] if bands else ""
        rows.append({
            "name": name,
            "band": band,
            "level": {"优秀": 3, "良好": 2, "一般": 1, "不匹配": 0}.get(band),
            "confidence": "high",
            "seen_score": bool(seen and seen[i]),
            "why": f"理由{i}",
        })
    return _json.dumps({"labels": rows, "未标注组数":
                        sum(1 for r in rows if not r["band"])},
                       ensure_ascii=False)


def test_json_unlabelled_rows_are_skipped(tmp_path):
    """**工具导出里没标的组 ⇒ 跳过**（不是报错）✓✓

    ⚠️ 报错的话 ⇒ 标注员标完 81 组一交就被打回 ⇒ 闸门形同虚设 ✓ ✗
    """
    who, rows = M.load_submission(_write(
        tmp_path, "A.json", _tool_export(["优秀", "", "一般"])))
    assert [r["name"] for r in rows] == ["留出_01", "留出_03"]


def test_json_all_unlabelled_is_rejected(tmp_path, capsys):
    """一格档位都没填 ⇒ **停下**（并说清是「没标完就导出了」）✓✓"""
    p = _write(tmp_path, "empty.json", _tool_export(["", "", ""]))
    with pytest.raises(SystemExit) as e:
        M.load_submission(p)
    assert e.value.code == 2
    err = capsys.readouterr().err
    assert "一格档位都没填" in err


def test_json_seen_score_is_kept(tmp_path):
    """**`seen_score` 必须原样带进去** ✓✓

    ⚠️ 评测判据里有「纯盲子集占比 ≥ 0.70」⇒ 这个字段灌水 = 判据失真 ✓ ✗
    """
    _, rows = M.load_submission(_write(
        tmp_path, "A.json", _tool_export(["优秀", "良好", "一般"],
                                          seen=[True, False, False])))
    assert [r["seen_score"] for r in rows] == [True, False, False]


# ---------------------------------------------------------------- 该挡住的要挡住

def test_both_sections_filled_is_rejected(tmp_path, capsys):
    """一份里 §1 与 §2 都填了 ⇒ **停下报错**（不许静默取后写的那节）✓✓"""
    p = _write(tmp_path, "mix.md",
               _template(s1=["优秀", "良好", "一般"], s2=["一般", "良好", "优秀"]))
    with pytest.raises(SystemExit) as e:
        M.load_submission(p)
    assert e.value.code == 2
    assert "都填了内容" in capsys.readouterr().err


def test_same_name_twice_with_different_band_is_rejected(tmp_path, capsys):
    """同一小节里同名组出现两次且档位不同 ⇒ 停下 ✓✓"""
    text = _template(s1=["优秀", "良好", "一般"])
    # ⚠️ 重复行要落在**同一小节里**（§1）⇒ 插在 §2 标题之前 ✓✓
    text = text.replace("## §2 标注员 B 的提交",
                        "| 留出_02 | 不匹配 | high | 否 | 重复行 |\n\n## §2 标注员 B 的提交")
    p = _write(tmp_path, "dup.md", text)
    with pytest.raises(SystemExit) as e:
        M.load_submission(p)
    assert e.value.code == 2
    assert "出现两次" in capsys.readouterr().err


def test_no_filled_row_is_rejected(tmp_path, capsys):
    """一格档位都没填 ⇒ 停下（并提示别填在 §3 里）✓✓"""
    p = _write(tmp_path, "empty.md", _template())
    with pytest.raises(SystemExit) as e:
        M.load_submission(p)
    assert e.value.code == 2
    assert "没一格档位" in capsys.readouterr().err


# ---------------------------------------------------------------- 裸表 / 退出码

def test_bare_table_without_headings_is_accepted(tmp_path):
    """只贴一张表回来（没有 § 小节标题）⇒ 照样认 ✓✓"""
    lines = ["| 组名 | 档位 | 把握 | 见过产品分 | 一句话理由 |", "|---|---|---|---|---|"]
    for i, name in enumerate(NAMES):
        lines.append(f"| {name} | 优秀 | medium | 否 | 裸表 |")
    p = _write(tmp_path, "bare.md", "\n".join(lines) + "\n")
    _, rows = M.load_submission(p)
    assert [r["name"] for r in rows] == NAMES


def test_data_error_exit_code_is_2(tmp_path, monkeypatch):
    """**数据不对 ⇒ 退出码 2**（与派发说明写的一致）✓✓
    ⚠️ 以前是 `SystemExit(消息)` ⇒ 退出码 **1** ⇒ 与文档对不上 ⇒ 脚本化调用会被坑 ✓✗
    """
    p = _write(tmp_path, "mix.md",
               _template(s1=["优秀", "良好", "一般"], s2=["一般", "良好", "优秀"]))
    monkeypatch.setattr(sys, "argv", [
        "merge_holdout_labels.py", "--a", p, "--expect", "3",
        "--out", str(tmp_path / "out.json")])
    with pytest.raises(SystemExit) as e:
        M.main()
    assert e.value.code == 2
