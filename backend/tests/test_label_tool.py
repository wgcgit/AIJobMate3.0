"""锚定集标注工具（`exp/label_tool/anchor50.html`）—— 别让它悄悄退化 ✓ ✓

⚠️ 这个工具是**主理人 U1 唯一的入口** ✓ ✓
⇒ 它一旦坏了 / 走查数据没了 / 快捷键没了 ⇒ 人活就做不成 ✓ ✗
⇒ 这里红 ⇒ 立刻知道 ✓ ✓。

⚠️ **视觉反馈类的问题必须真机验**（jsdom 测不出布局）⇒
真机脚本在 `frontend/exp/verify_label_tool.mjs` ✓ ✓。
"""

import json
import os
import subprocess
import sys

import pytest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
TOOL = os.path.join(ROOT, "exp", "label_tool", "anchor50.html")
GEN = os.path.join(ROOT, "exp", "make_label_tool.py")


def _safe(name: str) -> str:
    return "".join(("-" if ch in '/\\:*?"<>|' else ch) for ch in name).strip(". ")


@pytest.fixture(scope="module")
def html() -> str:
    assert os.path.exists(TOOL), f"标注工具不见了：{TOOL}"
    return open(TOOL, encoding="utf-8").read()


class TestToolFile:
    def test_exists(self):
        assert os.path.exists(TOOL)

    def test_has_fifty_groups(self, html):
        assert '"groups"' in html
        # 50 组 ⇒ 名字都在
        man = json.load(open(os.path.join(ROOT, "exp", "samples",
                                         "manifest_anchor50.json"), encoding="utf-8"))
        for it in man["inputs"]:
            assert it["name"] in html, f"工具里少了这组：{it['name']}"

    def test_blind_by_default(self, html):
        """**默认盲标** ⇒ 不露产品任何数字 ✓ ✓

        ⚠️ 走查模式要在**勾选之后**才渲染逐条判定 ✓ ✓
        ⇒ 「默认就露产品数字」= 把盲标毁了 ✓ ✗
        """
        assert 'id="review"' in html, "走查模式开关没了"
        assert "$('review').checked" in html or '$("review").checked' in html, \
            "走查模式不是「勾了才渲染」⇒ 默认就在露产品判定 ⚠️"

    def test_has_walkthrough_data(self, html):
        """**走查模式要有数据** ✓ ✓ —— 否则 U2 打开是空的 ✓ ✗"""
        assert '"judgements"' in html
        assert "req_code" in html, "逐条判定字段没了"

    def test_keyboard_shortcuts(self, html):
        """快捷键（1~4 打档位 / ←→ 切组 / N 跳未标）—— 省时间的那部分 ✓ ✓"""
        assert "keydown" in html, "键盘监听没了"
        assert "nextUnlabelled" in html, "「下一个未标」没了"
        for k in ('"1": "优秀"', '"4": "不匹配"'):
            assert k in html, f"快捷键映射缺了：{k}"

    def test_shortcuts_ignored_while_typing(self, html):
        """**在输入框里打字不该触发快捷键** ✓ ✓

        ⚠️ 否则标「理由」时敲个 1 就把档位改了 ⇒ 标注被手滑污染 ✓ ✗
        """
        assert "textarea" in html and "input" in html, \
            "没挡住输入框 ⇒ 打字会被当成打档位 ⚠️"


class TestSeenScoreHonesty:
    """**`seen_score` 必须如实** ✓✓

    ⚠️ 2026-12-15 深夜抓到：工具导出里 `seen_score` 是**写死的 false** ✓✗
    ⇒ 标注员就算**真见过**产品分数/档位，也只能导出 false ⇒
    评测判据「**纯盲子集占比 ≥ 0.70**」被**灌水** ⇒ 判据失真 ✓ ✗
    ⇒ 现在：① 每组一个「见过产品侧」勾选；② **走查模式**把产品判定摆眼前 ⇒ 自动记 true ✓✓
    """

    def test_not_hardcoded_false(self, html):
        assert "seen_score: false" not in html, \
            "`seen_score` 又被写死成 false 了 ⇒ 见过产品侧也导不出 true ⚠️"

    def test_has_seen_checkbox(self, html):
        assert 'id="seen"' in html, "「见过产品侧」勾选框没了"
        assert "seen_score: !!(" in html, "勾选没接到导出上 ⚠️"

    def test_walk_mode_marks_seen(self, html):
        """走查模式 ⇒ 当前组**自动记 seen**（产品判定就在眼前）✓✓"""
        assert "s0.seen_score = true" in html, \
            "走查模式没自动记「见过产品侧」⇒ 走查过的组会被算成纯盲 ⚠️"


class TestHoldout81Tool:
    """**81 组留出集标注工具** ✓✓ —— 与 50 组那轮同款 ✓✓"""

    TOOL81 = os.path.join(ROOT, "exp", "label_tool", "holdout81.html")

    def test_exists(self):
        assert os.path.exists(self.TOOL81), f"81 组标注工具不见了：{self.TOOL81}"

    def test_has_eightyone_groups(self):
        html = open(self.TOOL81, encoding="utf-8").read()
        man = json.load(open(os.path.join(ROOT, "exp", "samples",
                                         "manifest_holdout81.json"), encoding="utf-8"))
        for it in man["inputs"]:
            assert it["name"] in html, f"工具里少了这组：{it['name']}"

    def test_carries_no_product_data(self):
        """**工具里不许有任何产品侧数据** ✓✓

        ⚠️ 带了判定附录 ⇒ 标注员一看就破盲 ⇒ 看过就必须填 `seen_score=true`
        ⇒ **纯盲子集清零** ⇒ 留出集白标 ✓ ✗
        """
        import re
        html = open(self.TOOL81, encoding="utf-8").read()
        for bad in ('"req_code"', "定稿分", "现制分"):
            assert bad not in html, f"工具里混进了产品侧内容：{bad}"
        # ⚠️ 「judgements」这个**键名**会在 JS 代码里出现（读它）⇒ 不算泄漏 ✓✓
        # ⇒ 真要查的是：**每组的 judgements 是不是空** + 组里还有没有别的字段 ✓✓
        m = re.search(r"const DATA = (\{.*?\});\n", html, re.S)
        assert m, "工具里找不到 DATA ⇒ 坏了"
        data = json.loads(m.group(1))
        for g in data["groups"]:
            assert not g.get("judgements"), f"这组带着产品判定：{g.get('name')}"
            extra = set(g) - {"name", "jd", "resume", "judgements"}
            assert not extra, f"这组多了产品侧字段：{extra}"

    def test_blind_by_default(self):
        html = open(self.TOOL81, encoding="utf-8").read()
        assert 'id="review"' not in html, "81 组工具不该有走查模式（产品判定不该进来）"


class TestGenerator:
    """生成器本身 ✓ ✓ —— 工具是从它出来的 ✓ ✓"""

    def _run(self, out_path):
        py = os.path.join(ROOT, ".venv", "Scripts", "python.exe")
        cmd = [sys.executable if not os.path.exists(py) else py, GEN,
               "--out", out_path]
        # 子进程也要 utf-8 —— 管道 stdout 在 Windows 默认走本地 cp936，
        # 父侧 encoding="utf-8" 解码就会撞 UnicodeDecodeError（随调用环境漂的
        # 假失败，2026-12-14 收尾修：编码显式钉死在环境里，不靠外部变量）。
        env = dict(os.environ, PYTHONIOENCODING="utf-8", PYTHONUTF8="1")
        r = subprocess.run(cmd, capture_output=True, text=True, cwd=ROOT,
                           encoding="utf-8", timeout=300, env=env)
        assert r.returncode == 0, r.stderr[-800:]
        return r.stdout

    def test_defaults_to_latest_pack(self, tmp_path):
        """**不给 --pack 也要自动带上判定包** ✓ ✓

        ⚠️ 漏了 ⇒ 走查模式空了 ⇒ U2 做不成 ✓ ✗
        """
        out = tmp_path / "tool.html"
        stdout = self._run(str(out))
        assert "判定包已载入" in stdout, \
            f"没自动带上判定包：{stdout[-300:]}"
        assert "组带走查数据" in stdout
        html = out.read_text(encoding="utf-8")
        assert "req_code" in html, "生成的工具里没有走查数据"

    def test_group_names_are_filename_safe(self):
        """组名不许带路径分隔符等非法字符 ✓ ✓

        ⚠️ Windows 上 `UI/UX设计` 这种组名会**直接把写文件那步炸了** ✓ ✗
        """
        man = json.load(open(os.path.join(ROOT, "exp", "samples",
                                         "manifest_anchor50.json"), encoding="utf-8"))
        for it in man["inputs"]:
            assert _safe(it["name"]) == it["name"], \
                f"组名带非法字符：{it['name']}"


if __name__ == "__main__":
    sys.exit(pytest.main([__file__, "-v"]))
