"""桩 LLM HTTP 服务 —— **给 e2e 当假模型用** ✓ ✓

**为什么需要它** ✓ —— 快档 e2e 要走**真实的后端接口** ✓ ✓
（提交 → SSE 进度 → 报告 ✓ —— 那条链路里有结构化与证据抽取两次模型调用 ✓ ✗）
→ 打真模型的话 ✓ ✗ → **慢、烧钱、模型抽风就红** ✓ ✗
→ 所以起一个**本地桩** ✓ ✓ → 后端把 `OPENAI_BASE_URL` 指过来 ✓ ✓
→ **接口是真的，只有模型是假的** ✓ ✓。

**它做什么** ✓ —— 实现 OpenAI 兼容的两个端点 ✓ ✓：

| 端点 | 返回 |
| --- | --- |
| `POST /v1/chat/completions` | 按 schema 提示词挑一份固定 JSON ✓ ✓（**外面裹 `<think>`** ✓ ✓）|
| `POST /v1/embeddings` | 零向量 ✓ ✓（分析链路用不到 ✓ —— 防一手 ✓）|

**怎么认「这次要 requirements 还是 evidence」** ✓ ——
后端 `llm.py:chat_json` 把 `schema_hint` **拼进 user message** ✓ ✓
→ 所以从 `messages[0].content` 里**找那段 schema** ✓ ✓
→ schema 是个 JSON 模板 ✓ → 开头就是 `{"requirements": [` 或 `{"evidence": [` ✓ ✓。

**⚠️ 跟 `stub_fixtures.py` 共用同一份常量** ✓ ✓ —— 桩服务跟种子脚本**不会各说各话** ✓ ✓。

用法 ✓：
```bash
./.venv/Scripts/python.exe exp/stub_llm_server.py --port 8099
```
"""
from __future__ import annotations

import argparse
import json
import os
import sys
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from stub_fixtures import (  # noqa: E402
    STAGE_BY_SCHEMA,
    THINK_BLOCK,
    chat_payload_for,
    failing_stages,
)

#: 后端把 schema_hint 拼进 user message 时用的那句标记 ✓ ✓
#: —— 跟 `app/services/llm.py` 里那句**一模一样** ✓ ✓（改那边就得改这边 ✓ ✗）
SCHEMA_MARKER = "输出格式（严格 JSON，不要任何解释文字）："

#: 零向量的维度 ✓ ✓ —— 跟 `stub_fixtures.StubLLM.embed` 一致 ✓ ✓
EMBED_DIM = 768


def detect_schema(content: str) -> str:
    """从 user message 里认出**这次要哪种 JSON** ✓ ✓。

    **优先看 schema 那段** ✓ ✓ —— 因为整段 message 里还有 system 与 JD 正文 ✓ ✗
    → 全段搜关键词的话 ✓ ✗ → **JD 里万一出现「requirements」就认错了** ✓ ✗
    → 所以**先切出 schema 段** ✓ ✓ → 段里再找 ✓ ✓。

    ⚠️ **judging 阶段要排在 evidence 前面** ✓ ✓ ——
    逐项判定的 schema_hint 里**也含 `"evidence"`** ✓ ✗
    → 先认 `"requirements"` ✓ ✓ → 再认 `"verdict"` ✓ ✓ → 最后才是 `"evidence"` ✓ ✓。
    """
    idx = content.find(SCHEMA_MARKER)
    schema_part = content[idx + len(SCHEMA_MARKER):] if idx >= 0 else content
    # schema_hint 后面跟一个空行，再是 user prompt ✓ —— 只看空行前那一段 ✓ ✓
    schema_part = schema_part.split("\n\n")[0]
    head = schema_part.lstrip()[:400]
    if '"requirements"' in head:
        return "requirements"
    if '"verdict"' in head:
        return "judging"
    if '"evidence"' in head:
        return "evidence"
    # 兜底 ✓ —— schema 没找到就整段搜 ✓ ✓
    if "requirements" in content:
        return "requirements"
    if "verdict" in content:
        return "judging"
    if "evidence" in content:
        return "evidence"
    return ""


def build_chat_response(content: str, model: str, schema_hint: str | None = None) -> dict:
    """拼一个 OpenAI 兼容的 chat.completion 响应 ✓ ✓。"""
    if schema_hint is None:
        schema_hint = detect_schema(content)
    payload = chat_payload_for(schema_hint, content)
    text = THINK_BLOCK + json.dumps(payload, ensure_ascii=False)
    return {
        "id": "chatcmpl-stub",
        "object": "chat.completion",
        "created": int(time.time()),
        "model": model,
        "choices": [
            {
                "index": 0,
                "message": {"role": "assistant", "content": text},
                "finish_reason": "stop",
            }
        ],
        "usage": {"prompt_tokens": 0, "completion_tokens": 0, "total_tokens": 0},
    }


def build_embedding_response(texts: list[str], model: str) -> dict:
    """拼一个 OpenAI 兼容的 embeddings 响应 ✓ ✓ —— 零向量 ✓ ✓。"""
    return {
        "object": "list",
        "data": [
            {
                "object": "embedding",
                "embedding": [0.0] * EMBED_DIM,
                "index": i,
            }
            for i, _ in enumerate(texts)
        ],
        "model": model,
        "usage": {"prompt_tokens": 0, "total_tokens": 0},
    }


class StubHandler(BaseHTTPRequestHandler):
    """只实现桩模型要用的那两个端点 ✓ ✓。"""

    # ⚠️ **不往 stderr 打请求日志** ✓ ✓ —— uvicorn 的日志混进来会看不清 ✓ ✗
    def log_message(self, fmt: str, *args) -> None:  # noqa: A003
        pass

    def _send(self, payload: dict, status: int = 200) -> None:
        body = json.dumps(payload, ensure_ascii=False).encode("utf-8")
        self.send_response(status)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def do_GET(self) -> None:  # noqa: N802
        if self.path.rstrip("/").endswith("/health"):
            self._send({"status": "ok", "role": "stub-llm"})
            return
        self._send({"error": "not found"}, status=404)

    def do_POST(self) -> None:  # noqa: N802
        length = int(self.headers.get("Content-Length") or 0)
        raw = self.rfile.read(length) if length else b"{}"
        try:
            req = json.loads(raw.decode("utf-8"))
        except Exception:
            self._send({"error": "bad json"}, status=400)
            return

        if self.path.rstrip("/").endswith("/chat/completions"):
            messages = req.get("messages") or []
            content = ""
            for m in messages:
                if m.get("role") == "user":
                    content = m.get("content") or ""
                    break
            # ⚠️ **失败开关** ✓ ✓ —— 认完阶段再看要不要故意失败 ✓ ✓
            # → 返回 500 → 后端的模型调用真的抛异常 ✓ ✓
            # → 后端就会走**真的兜底路径** ✓ ✓ → 报告里带 `fallback_error` ✓ ✓
            # ⚠️ **默认全关** ✓ ✓ —— 不设环境变量时这个桩跟以前一模一样 ✓ ✓。
            schema_hint = detect_schema(content)
            stage = STAGE_BY_SCHEMA.get(schema_hint)
            if stage and stage in failing_stages():
                self._send(
                    {
                        "error": {
                            "message": f"stub: {stage} 阶段故意失败",
                            "type": "stub_failure",
                        }
                    },
                    status=500,
                )
                return
            self._send(build_chat_response(content, req.get("model") or "stub", schema_hint))
            return

        if self.path.rstrip("/").endswith("/embeddings"):
            raw_input = req.get("input")
            if isinstance(raw_input, str):
                texts = [raw_input]
            elif isinstance(raw_input, list):
                texts = [str(x) for x in raw_input]
            else:
                texts = []
            self._send(build_embedding_response(texts, req.get("model") or "stub"))
            return

        self._send({"error": "not found"}, status=404)


def main() -> int:
    ap = argparse.ArgumentParser(description="起一个桩 LLM 服务（OpenAI 兼容）")
    ap.add_argument("--port", type=int, default=8099)
    args = ap.parse_args()

    server = ThreadingHTTPServer(("127.0.0.1", args.port), StubHandler)
    print(f"桩 LLM 已起：http://127.0.0.1:{args.port}/v1", flush=True)
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        server.server_close()
    return 0


if __name__ == "__main__":
    sys.exit(main())
