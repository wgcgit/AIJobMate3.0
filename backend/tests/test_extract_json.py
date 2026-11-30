"""JSON 提取 —— 被推理模型的思考块逼出来的

MiniMax-M2.7 每次回答前面都带 `<think>…</think>`，
思考块里往往也写着 JSON。

原来的提取用「第一个 `{` 到最后一个 `}`」定位 ——
思考块里的 `{` 和真 JSON 的 `}` 拼在一起，切出来是垃圾，解析必然失败。
结构化那一步于是静默降级成规则匹配：报告出来了，要求却切得又粗又不对。

这些用例锁的就是这一条。
"""

from app.services.llm import extract_json, strip_think


class TestStripThink:

    def test_removes_closed_think_block(self):
        assert strip_think("<think>想了很久</think>结论") == "结论"

    def test_removes_unclosed_think_block(self):
        """模型被截断时思考块会没闭合 —— 后面的全丢，不能留残渣。"""
        assert strip_think("<think>想了很久没说完") == ""

    def test_leaves_plain_text_alone(self):
        assert strip_think("没有思考块") == "没有思考块"

    def test_multiple_think_blocks(self):
        assert strip_think("<think>a</think>x<think>b</think>y") == "xy"


class TestExtractJsonWithThink:

    def test_json_after_think_block(self):
        content = '<think>先想想格式 {"requirements": []}</think>\n{"requirements": [{"text": "x"}]}'
        assert extract_json(content) == {"requirements": [{"text": "x"}]}

    def test_json_inside_think_block_only(self):
        """模型只在心里给了 JSON —— 那就当没有。"""
        with __import__("pytest").raises(ValueError):
            extract_json('<think>{"requirements": []}</think>')

    def test_fenced_json_after_think(self):
        content = '<think>思考</think>\n```json\n{"ok": true}\n```'
        assert extract_json(content) == {"ok": True}

    def test_think_containing_braces_before_real_json(self):
        """思考块里有花括号、真 JSON 在后面 —— 关键回归用例。"""
        content = (
            "<think>We need produce strict JSON. "
            'Format: {"requirements": [{"text": "...", "level": "must"}]} '
            "</think>\n"
            '{"requirements": [{"text": "精通 Java", "level": "must"}]}'
        )
        assert extract_json(content)["requirements"][0]["text"] == "精通 Java"


class TestExtractJsonPlain:

    def test_plain_json(self):
        assert extract_json('{"ok": true}') == {"ok": True}

    def test_plain_array(self):
        assert extract_json('[1, 2, 3]') == [1, 2, 3]

    def test_fenced_json(self):
        assert extract_json('```json\n{"ok": 1}\n```') == {"ok": 1}

    def test_json_with_trailing_prose(self):
        assert extract_json('{"ok": 1}\n以上是我的分析。') == {"ok": 1}

    def test_json_with_leading_prose(self):
        assert extract_json('好的，结果如下：{"ok": 1}') == {"ok": 1}

    def test_nested_json(self):
        content = '{"a": {"b": {"c": [1, 2]}}, "d": "}"}'
        assert extract_json(content) == {"a": {"b": {"c": [1, 2]}}, "d": "}"}

    def test_brace_inside_string(self):
        """字符串里的花括号不能被当成结构边界。"""
        assert extract_json('{"note": "这里是 } 和 {", "v": 2}') == {
            "note": "这里是 } 和 {", "v": 2
        }

    def test_escaped_quote_in_string(self):
        assert extract_json('{"note": "他说\\"好\\"", "v": 2}') == {
            "note": '他说"好"', "v": 2
        }

    def test_empty_content_raises(self):
        with __import__("pytest").raises(ValueError):
            extract_json("")

    def test_no_json_raises(self):
        with __import__("pytest").raises(ValueError):
            extract_json("这里没有任何 JSON")
