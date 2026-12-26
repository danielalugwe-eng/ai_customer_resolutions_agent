import json
from dataclasses import dataclass, field
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from threading import Thread

import pytest
from retail.errors import ModelProviderError
from retail.model_providers import ModelRuntime, post_local_json
from retail.support import redact_message

from qa.hybrid_ai_2026_11_24.test_provider_boundaries import configuration, local_reply


@dataclass
class FakeReply:
    status: int = 200
    content_type: str = "application/json"
    body: bytes = b"{}"
    requests: list = field(default_factory=list)


@pytest.fixture(scope="module")
def fake_local_endpoint():
    state = FakeReply()

    class Handler(BaseHTTPRequestHandler):
        def do_POST(self):
            length = int(self.headers["Content-Length"])
            state.requests.append(
                {
                    "path": self.path,
                    "body": self.rfile.read(length),
                    "content_type": self.headers.get("Content-Type"),
                }
            )
            self.send_response(state.status)
            self.send_header("Content-Type", state.content_type)
            self.send_header("Content-Length", str(len(state.body)))
            if state.status == 302:
                self.send_header(
                    "Location", "http://127.0.0.1:11434/redirect-must-not-be-followed"
                )
            self.end_headers()
            self.wfile.write(state.body)

        def do_GET(self):
            state.requests.append({"path": self.path, "method": "GET"})
            self.send_response(200)
            self.end_headers()

        def log_message(self, format, *args):
            return

    try:
        server = ThreadingHTTPServer(("127.0.0.1", 11434), Handler)
    except OSError as error:
        pytest.skip("Fixed local fixture port unavailable: " + type(error).__name__)
    server.daemon_threads = True
    thread = Thread(target=server.serve_forever, daemon=True)
    thread.start()
    try:
        yield state
    finally:
        server.shutdown()
        server.server_close()
        thread.join(timeout=5)
        assert not thread.is_alive()


def test_actual_urllib_post_serialization_and_structured_response(
    fake_local_endpoint, monkeypatch
):
    state = fake_local_endpoint
    state.status = 200
    state.content_type = "application/json"
    state.body = json.dumps(local_reply()).encode()
    state.requests.clear()
    monkeypatch.setenv("HTTP_PROXY", "http://127.0.0.1:9")
    monkeypatch.setenv("ALL_PROXY", "http://127.0.0.1:9")
    monkeypatch.setenv("NO_PROXY", "")
    provider = ModelRuntime(configuration()).new_provider(redact_message)
    assert provider.classify("Please track my parcel") == "order"
    assert len(state.requests) == 1 and state.requests[0]["path"] == "/api/chat"
    request = json.loads(state.requests[0]["body"])
    assert request["stream"] is False and request["model"] == "qwen3:0.6b"
    assert request["format"]["properties"]["intent"]["enum"]
    assert state.requests[0]["content_type"] == "application/json"
    assert (
        provider.telemetry()["status"] == "completed"
        and provider.telemetry()["paid_api_calls"] == 0
    )


@pytest.mark.parametrize(
    "status,content_type,body,error",
    [
        (302, "application/json", b"{}", "model_http_error"),
        (500, "application/json", b'{"error":"fixture failure"}', "model_http_error"),
        (200, "text/html", b"<html>not-json</html>", "model_content_type"),
        (200, "application/json", b"x" * 65537, "model_response_limit"),
        (200, "application/json", b"{broken", "model_invalid_json"),
        (200, "application/json", b"[]", "model_response_shape"),
    ],
)
def test_real_transport_denies_redirect_invalid_size_type_or_shape(
    fake_local_endpoint, status, content_type, body, error
):
    state = fake_local_endpoint
    state.status = status
    state.content_type = content_type
    state.body = body
    state.requests.clear()
    with pytest.raises(ModelProviderError, match=error):
        post_local_json(
            "http://127.0.0.1:11434/api/chat",
            {"fixture": True},
            {"Content-Type": "application/json"},
            2,
        )
    assert len(state.requests) == 1
    assert state.requests[0]["path"] == "/api/chat"
