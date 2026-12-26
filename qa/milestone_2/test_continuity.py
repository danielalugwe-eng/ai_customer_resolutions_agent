from qa.milestone_2.test_support_security import conversation, message, purchase


def test_received_size_claim_survives_followup_without_becoming_verified(buyer):
    order = purchase(buyer)
    item = conversation(buyer)
    initial = message(buyer, item["id"], "I received the wrong size for order " + order["id"])
    assert "What size did you receive" in initial["messages"][-1]["content"]
    reported = message(buyer, item["id"], "I received EU43")
    assert "EU43" in reported["messages"][-1]["content"]
    followup = message(buyer, item["id"], "What happens next?")
    text = followup["messages"][-1]["content"]
    assert "EU43" in text and "not been independently verified" in text
    assert "What size did you receive" not in text
    assert "DEMO-0-4-EU42" in text
    assert followup["status"] == "escalated"
