"""tag_signal_overrides 覆盖层：按标签名整体替换派生信号 ✓"""
import json, os, sys
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from app.data.build_vocabulary import apply_signal_overrides, load_signal_overrides


def _rows():
    return [{"id": "13", "name": "Python后端开发", "desc": "使用 Python 进行后端服务开发"},
            {"id": "20", "name": "绩效管理", "desc": "制定绩效指标并组织考核"}]


def test_override_replaces_derived_signals():
    signals = {"13": ["后端服务", "开发"], "20": ["绩效指标", "考核"]}
    overrides = {"Python后端开发": ["Python", "FastAPI", "Django"]}
    out, unknown = apply_signal_overrides(signals, _rows(), overrides)
    assert out["13"] == ["Python", "FastAPI", "Django"]
    assert out["20"] == ["绩效指标", "考核"]          # 未覆盖的不动
    assert unknown == []


def test_unknown_tag_name_is_reported_not_applied():
    signals = {"13": ["后端服务"]}
    out, unknown = apply_signal_overrides(signals, _rows(), {"不存在的标签": ["x"]})
    assert out["13"] == ["后端服务"]
    assert unknown == ["不存在的标签"]


def test_override_signals_are_cleaned():
    signals = {"13": ["后端服务"]}
    out, _ = apply_signal_overrides(signals, _rows(), {"Python后端开发": ["Python", "", "Python", "  "]})
    assert out["13"] == ["Python"]                    # 去空、去重、strip


def test_override_hits_every_same_name_tag():
    """同名标签（如两个「Kafka消息队列」）必须全部套用覆盖集，不能只改最后一条。"""
    rows = [{"id": "37", "name": "Kafka消息队列", "desc": "使用 Kafka 做消息队列"},
            {"id": "473", "name": "Kafka消息队列", "desc": "同名的另一条"}]
    signals = {"37": ["高吞吐消息处理"], "473": ["kafka"]}
    out, unknown = apply_signal_overrides(signals, rows, {"Kafka消息队列": ["Kafka", "消息队列"]})
    assert out["37"] == ["Kafka", "消息队列"]
    assert out["473"] == ["Kafka", "消息队列"]
    assert unknown == []


def test_load_signal_overrides_roundtrip(tmp_path):
    p = tmp_path / "o.json"
    p.write_text(json.dumps({"A": ["a1"]}, ensure_ascii=False), encoding="utf-8")
    assert load_signal_overrides(str(p)) == {"A": ["a1"]}
