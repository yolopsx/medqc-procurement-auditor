"""服务端 API 冒烟测试：真实绑定随机本地端口，不触碰外部网络。"""

import json
import threading
import urllib.request
from http.server import ThreadingHTTPServer

import pytest

from medqc_auditor.server import Handler


@pytest.fixture(scope="module")
def server_url():
    httpd = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
    thread = threading.Thread(target=httpd.serve_forever, daemon=True)
    thread.start()
    try:
        yield f"http://127.0.0.1:{httpd.server_address[1]}"
    finally:
        httpd.shutdown()
        httpd.server_close()
        thread.join(timeout=3)


def _post(url, payload):
    req = urllib.request.Request(
        url,
        data=json.dumps(payload).encode("utf-8"),
        headers={"Content-Type": "application/json"},
        method="POST",
    )
    with urllib.request.urlopen(req, timeout=5) as resp:
        return resp.status, json.loads(resp.read().decode("utf-8"))


def _get(url):
    with urllib.request.urlopen(url, timeout=5) as resp:
        return resp.status, resp.read()


def test_health(server_url):
    status, body = _get(server_url + "/api/health")
    assert status == 200
    assert json.loads(body)["ok"] is True


def test_index_served(server_url):
    status, body = _get(server_url + "/")
    assert status == 200
    assert b"medqc-procurement-auditor" in body
    for label in ("100% 虚构", "多参数中央监护", "高端螺旋"):
        assert label in body.decode("utf-8")


def test_audit_endpoint(server_url):
    status, body = _post(server_url + "/api/audit", {"text": "整机重量为 4.25kg。"})
    assert status == 200
    assert body["summary"]["total"] >= 1
    assert body["findings"][0]["ruleId"] == "FIXED_VALUE"


def test_audit_rejects_empty(server_url):
    with pytest.raises(urllib.error.HTTPError) as exc:
        _post(server_url + "/api/audit", {"text": "   "})
    with exc.value as response:
        assert response.code == 400


def test_tco_endpoint(server_url):
    status, body = _post(server_url + "/api/tco", {
        "budget": 320, "years": 8, "warrantyYears": 2,
        "serviceRate": 0.085, "partsCost": 12, "consumablesCost": 6,
    })
    assert status == 200
    assert body["total"] == pytest.approx(627.2, rel=1e-6)
    assert body["serviceRateOverRedline"] is True


def test_tco_rejects_bad_input(server_url):
    with pytest.raises(urllib.error.HTTPError) as exc:
        _post(server_url + "/api/tco", {"budget": -1})
    with exc.value as response:
        assert response.code == 400


def test_tco_rejects_nonfinite_values(server_url):
    with pytest.raises(urllib.error.HTTPError) as exc:
        _post(server_url + "/api/tco", {"budget": "NaN"})
    with exc.value as response:
        assert response.code == 400


def test_prompt_endpoint(server_url):
    status, body = _post(server_url + "/api/prompt", {"text": "整机重量为 4.25kg。"})
    assert status == 200
    assert "待审查采购技术参数" in body["prompt"]


def test_unknown_api_404(server_url):
    with pytest.raises(urllib.error.HTTPError) as exc:
        _post(server_url + "/api/unknown", {})
    with exc.value as response:
        assert response.code == 404


def test_no_path_traversal(server_url):
    with pytest.raises(urllib.error.HTTPError) as exc:
        _get(server_url + "/samples/../../medqc_auditor/server.py")
    with exc.value as response:
        assert response.code in (403, 404)
