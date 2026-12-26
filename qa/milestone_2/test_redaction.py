from retail.support import redact_message


def test_numeric_order_identifiers_survive_redaction_while_contact_values_do_not():
    identifier = "11111111-1111-4111-8111-111111111111"
    source = f"Track {identifier}; email=fake@example.com password=qa-private-canary phone +1 312 555 0199"
    result = redact_message(source)
    assert identifier in result
    assert "fake@example.com" not in result
    assert "qa-private-canary" not in result
    assert "312 555 0199" not in result
