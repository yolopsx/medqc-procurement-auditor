"""零依赖 HTTP 服务：静态前端、审查、测算和 AI 结果校验。

安全边界
--------
- 只绑定 127.0.0.1；
- 不记录请求体（采购文本可能含敏感信息），访问日志仅记录方法与路径；
- 静态文件限制在指定目录，导入文件由浏览器转为文本；
- AI 接口由浏览器直接调用，服务端不接触 API Key。
"""

from __future__ import annotations

import json
import socket
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import unquote, urlparse

from .document import read_document
from .engine import AuditResult, audit_document
from .evidence import DEFAULT_FRAMEWORK, FRAMEWORKS, SCOPES, evidence_for
from .prompt import build_prompt, validate_review
from .tco import TcoInput, compute_tco

PACKAGE_ROOT = Path(__file__).resolve().parent
WEB_ROOT = PACKAGE_ROOT / "web"
SAMPLES_ROOT = PACKAGE_ROOT / "samples"
SAMPLE_FILES = {1: "sample1_中央监护系统.md", 2: "sample2_螺旋CT.md"}
MAX_REQUEST_BYTES = 2_000_000


def finding_to_dict(f, framework: str = DEFAULT_FRAMEWORK) -> dict:
    return {
        "ruleId": f.rule_id,
        "category": f.category,
        "severity": f.severity,
        "severityLabel": f.severity_label,
        "lineNo": f.line_no,
        "isAbsence": f.is_absence,
        "locationLabel": f.location_label,
        "excerpt": f.excerpt,
        "basis": f.basis,
        "suggestion": f.suggestion,
        "owner": f.owner,
        "highlight": f.highlight,
        "topic": f.meta.get("topic"),
        "relatedLines": [line for line in f.meta.get("related", ()) if line != f.line_no],
        "evidence": evidence_for(f.meta.get("evidence"), framework),
    }


def result_to_dict(result: AuditResult) -> dict:
    return {
        "findings": [finding_to_dict(f, result.framework) for f in result.findings],
        "lineCount": result.line_count,
        "charCount": result.char_count,
        "scannedRules": result.scanned_rules,
        "deviceKind": result.device_kind,
        "summary": result.summary,
        "framework": result.framework,
        "frameworkLabel": FRAMEWORKS[result.framework],
        "scope": result.scope,
        "scopeLabel": SCOPES[result.scope],
    }


class Handler(BaseHTTPRequestHandler):
    server_version = "medqc-auditor/0.1"

    # -- 日志：不打印 body、不打印 query 中的敏感字段 ---------------------
    def log_message(self, fmt, *args):  # noqa: N802
        print(f"[{self.log_date_time_string()}] {self.command} {urlparse(self.path).path}")

    def _send_json(self, payload: dict, status: int = 200) -> None:
        body = json.dumps(payload, ensure_ascii=False).encode("utf-8")
        self.send_response(status)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        self.send_header("X-Content-Type-Options", "nosniff")
        self.end_headers()
        self.wfile.write(body)

    def _read_json(self) -> dict:
        if self.headers.get_content_type() != "application/json":
            raise ValueError("请求须为 application/json")
        length = int(self.headers.get("Content-Length", "0") or 0)
        if length <= 0:
            return {}
        if length > MAX_REQUEST_BYTES:
            self.close_connection = True
            raise ValueError("请求超过 2 MB，请拆分文档")
        payload = json.loads(self.rfile.read(length).decode("utf-8"))
        if not isinstance(payload, dict):
            raise ValueError("请求须为 JSON 对象")
        return payload

    # -- 路由 ------------------------------------------------------------
    def do_GET(self):  # noqa: N802
        path = urlparse(self.path).path
        if path == "/api/health":
            self._send_json({"ok": True, "version": "0.1.0", "offline": True})
            return
        self._serve_static(path)

    def do_POST(self):  # noqa: N802
        path = urlparse(self.path).path
        try:
            if path == "/api/audit":
                self._handle_audit()
            elif path == "/api/tco":
                self._handle_tco()
            elif path == "/api/prompt":
                self._handle_prompt()
            elif path == "/api/review/validate":
                payload = self._read_json()
                if not all(isinstance(payload.get(field), str) for field in ("text", "content")):
                    raise ValueError("需要原文与模型返回文本")
                self._send_json(validate_review(
                    payload["content"], payload["text"], payload.get("format", "json"),
                    payload.get("framework", DEFAULT_FRAMEWORK),
                ))
            else:
                self._send_json({"error": "not found"}, 404)
        except ValueError as exc:
            self._send_json({"error": str(exc)}, 400)
        except Exception as exc:  # 兜底：不回显请求体
            self._send_json({"error": f"服务端处理失败：{type(exc).__name__}"}, 500)

    def _handle_audit(self) -> None:
        payload = self._read_json()
        text = payload.get("text", "")
        if not isinstance(text, str) or not text.strip():
            self._send_json({"error": "未提供采购参数文本"}, 400)
            return
        result = audit_document(text, payload.get("framework", DEFAULT_FRAMEWORK), payload.get("scope", "excerpt"))
        self._send_json(result_to_dict(result))

    def _handle_tco(self) -> None:
        payload = self._read_json()
        try:
            data = TcoInput(
                budget=float(payload.get("budget", 0)),
                years=int(payload.get("years", 8)),
                warranty_years=int(payload.get("warrantyYears", 2)),
                service_rate=float(payload.get("serviceRate", 0.085)),
                parts_cost=float(payload.get("partsCost", 0)),
                consumables_cost=float(payload.get("consumablesCost", 0)),
            )
            result = compute_tco(data)
        except (TypeError, ValueError) as exc:
            self._send_json({"error": f"TCO 输入无效：{exc}"}, 400)
            return
        self._send_json({
            "purchase": round(result.purchase, 2),
            "postCost": round(result.post_cost, 2),
            "total": round(result.total, 2),
            "waterLineRatio": round(result.water_line_ratio, 4),
            "items": [
                {"key": i.key, "label": i.label, "amount": round(i.amount, 2),
                 "ratio": round(i.ratio, 4), "color": i.color}
                for i in result.items
            ],
            "warnings": result.warnings,
            "serviceRateOverRedline": result.service_rate_over_redline,
            "redLine": 0.08,
            "inputs": result.inputs,
        })

    def _handle_prompt(self) -> None:
        payload = self._read_json()
        text = payload.get("text", "")
        if not isinstance(text, str) or not text.strip():
            self._send_json({"error": "未提供采购参数文本"}, 400)
            return
        result = audit_document(text, payload.get("framework", DEFAULT_FRAMEWORK), payload.get("scope", "excerpt"))
        self._send_json({"prompt": build_prompt(result, text, payload.get("format", "json"))})


    def _serve_static(self, path: str) -> None:
        path = unquote(path)
        if path in ("/", "/index.html"):
            target = WEB_ROOT / "index.html"
        elif path.startswith("/samples/"):
            rel = path[len("/samples/"):]
            candidate = (SAMPLES_ROOT / rel).resolve()
            if SAMPLES_ROOT.resolve() not in candidate.parents:
                self._send_json({"error": "forbidden"}, 403)
                return
            target = candidate
        else:
            # 归一化并限制在 web/ 目录内，防止目录穿越
            rel = path.lstrip("/")
            candidate = (WEB_ROOT / rel).resolve()
            if WEB_ROOT.resolve() not in candidate.parents and candidate != WEB_ROOT.resolve():
                self._send_json({"error": "forbidden"}, 403)
                return
            target = candidate
        if not target.is_file():
            self._send_json({"error": "not found"}, 404)
            return
        suffix = target.suffix.lower()
        ctype = {
            ".html": "text/html; charset=utf-8",
            ".css": "text/css; charset=utf-8",
            ".js": "application/javascript; charset=utf-8",
            ".svg": "image/svg+xml",
            ".png": "image/png",
            ".json": "application/json; charset=utf-8",
            ".md": "text/plain; charset=utf-8",
        }.get(suffix, "application/octet-stream")
        body = target.read_bytes()
        if target == WEB_ROOT / "index.html":
            samples = {key: read_document(SAMPLES_ROOT / name) for key, name in SAMPLE_FILES.items()}
            body = body.replace(b'{"embeddedSamples":false}', json.dumps(samples, ensure_ascii=False).replace("<", "\\u003c").encode("utf-8"))
        self.send_response(200)
        self.send_header("Content-Type", ctype)
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        self.wfile.write(body)


def find_free_port(start: int = 8761) -> int:
    port = start
    for _ in range(50):
        with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as sock:
            if sock.connect_ex(("127.0.0.1", port)) != 0:
                return port
            port += 1
    raise RuntimeError("未找到可用端口")


def serve(port: int | None = None) -> int:
    actual_port = port or find_free_port()
    httpd = ThreadingHTTPServer(("127.0.0.1", actual_port), Handler)
    print(f"medqc-procurement-auditor 已启动： http://127.0.0.1:{actual_port}")
    print("按 Ctrl+C 停止")
    try:
        httpd.serve_forever()
    except KeyboardInterrupt:
        print("\n正在停止…")
    finally:
        httpd.server_close()
    return 0


if __name__ == "__main__":
    raise SystemExit(serve())
