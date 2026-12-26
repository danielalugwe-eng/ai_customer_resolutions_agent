from uuid import uuid4

from retail.support import redact_message
from tests.conftest import register
from tests.test_commerce import BASE, headers


def test_redaction_keeps_order_identifiers_but_removes_sensitive_values() -> None:
    identifier = "11111111-1111-4111-8111-111111111111"
    text = redact_message(f"Order {identifier} card 4111111111111111 email demo@example.com")
    assert identifier in text
    assert "4111111111111111" not in text
    assert "demo@example.com" not in text
    assert identifier not in redact_message("token: " + identifier)


def test_wrong_size_reply_remembers_customer_report_without_verifying_it(shop: dict) -> None:
    client = shop["client"]
    csrf, _ = register(client)
    path = BASE + "/support/conversations"
    opened = client.post(path, json={}, headers=headers(csrf))
    assert opened.status_code == 201
    path += "/" + opened.json()["id"] + "/messages"
    for question in ["I received the wrong size", "I received EU43", "What can we do next?"]:
        result = client.post(
            path, json={"content": question, "request_id": str(uuid4())}, headers=headers(csrf)
        )
        assert result.status_code == 200
    answer = result.json()["messages"][-1]["content"]
    assert "EU43" in answer
    assert "not been independently verified" in answer
    assert "What size did you receive?" not in answer
    assert "owner confirmation" in answer
