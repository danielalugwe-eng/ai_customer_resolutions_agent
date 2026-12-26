"""Findings of the independent review of Milestone 009 (F1-01 to F1-14), checked after the fixes.

Run:  backend/.venv/Scripts/python.exe -B -X utf8 -m pytest -p no:cacheprovider -q \
      qa/session_009/test_review_findings.py
"""

import re
import subprocess
from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from pydantic import ValidationError
from retail.agents import DeterministicProvider, requests_human_review
from retail.settings import Settings
from retail.support import redact_message

from qa.engineering import run_disposable_engineering_tests as db01
from qa.milestone_1.conftest import Shopper
from qa.milestone_2.test_support_security import conversation, message
from qa.session_005.standin import provision_staff, standin_app

ROOT = Path(__file__).resolve().parents[2]
PASSWORD = "Fictional-standin-staff-9"
BASE = "/api/v1/merchants/juniper"
ORDER = "JUNIPER-0123456789AB"
REQUIRED = {
    "ENVIRONMENT": "local",
    "COOKIE_SECURE": "false",
    "DATABASE_URL": "postgresql+psycopg://nobody@127.0.0.1/none",
    "APP_SECRET": "x" * 40,
}


@pytest.fixture
def standin(tmp_path):
    app, engine = standin_app(tmp_path / "review.db", inspector=False)
    with TestClient(app):
        yield app, engine
    engine.dispose()


@pytest.fixture
def buyer(standin):
    shopper = Shopper(standin[0])
    shopper.register()
    yield shopper
    shopper.close()


# --- F1-01: asking for a person ---------------------------------------------------------


@pytest.mark.parametrize(
    "text",
    [
        # The reviewer's phrases.
        "I want to speak to someone",
        "Can I speak to an agent?",
        "Get me a human",
        "Could I please speak to a human?",
        "No, I want to speak to a human",
        "I want to speak to a human because my order is late",
        "Can I talk to someone?",
        "I want an agent",
        "agent please",
        "Human",
        "I want to talk to a real human",
        "Please put me through to a person",
        "Can someone call me?",
        "I need help from a human",
        "Can I speak with a human being?",
        "I want to talk to your manager",
        "I want a human to look at this",
        "Is there a person I can talk to?",
        "I really need to speak to a human",
        "I want to speak to customer service",
        "I need to talk to a human, this is urgent",
        "I would like to speak to a human\nMy order is late",
        "I want to speak to a human, where is my order?",
        "I demand to speak to a human",
        # New ones, written after the rule.
        "This is useless. How do I chat with an actual person?",
        "why can't I speak to a human",
        "I don't want a bot, I want to speak to a person",
        "I am not happy and I want to talk to a supervisor",
        "escalate this to a manager",
        "Why don't you just connect me to somebody",
        "Is anyone there I can speak to?",
        "i wanna talk to a human",
        "Hello, may I have a word with a member of staff?",
        "Put me in touch with your team",
        "Can you get someone to call me?",
        "Who can I speak to about this?",
        "no bots, human please",
        "transfer to agent",
        "I want someone from your team to contact me",
        "I want to speak to a Juniper employee",
        "I'd rather talk to a person",
        "Operator!",
    ],
)
def test_ordinary_ways_of_asking_for_a_person_are_understood(text):
    assert requests_human_review(text)


@pytest.mark.parametrize(
    "text",
    [
        "I do not want to speak to a human",
        "Please don't connect me to an agent",
        "No need to speak to someone, where is my order?",
        "I never asked to speak to a manager",
        "I spoke to a human yesterday",
        "The courier left it with a person next door",
        "Can someone deliver it on Friday?",
        "I want someone to deliver it on Friday",
        "Do you sell agent costumes?",
        "I want a human anatomy poster",
        "Is the manager's chair in stock?",
        "Can you talk about the lamp?",
        "My friend wrote: 'connect me to a human'",
        "Was it handed to a person at my address?",
        "I'm not asking to speak to a human",
        "Can someone help me find a lamp?",
        "Will a person deliver it?",
        "I don't need an agent, just the status",
        "Is this a human or a bot?",
        "Does the lamp go with the team shirt?",
    ],
)
def test_other_mentions_of_people_are_not_a_request(text):
    assert not requests_human_review(text)


def test_the_request_is_saved_for_staff(buyer):
    chat = message(
        buyer, conversation(buyer)["id"], "I want to speak to someone because it is late"
    )
    assert chat["status"] == "escalated"
    assert re.search(r"ESC-[0-9A-F]+", chat["messages"][-1]["content"])


# --- F1-02: the settings template -------------------------------------------------------


def template() -> str:
    guide = (ROOT / "docs/engineering/AI_PROVIDER_SETUP.md").read_text(encoding="utf-8")
    return re.search(r"## Settings template.*?```text\n(.*?)```", guide, re.S).group(1)


def load(tmp_path, monkeypatch, text) -> Settings:
    for name in ("OPENAI_API_KEY", "OPENAI_SPEND_LIMIT_USD", "SUPPORT_MODEL_MODE"):
        monkeypatch.delenv(name, raising=False)
    for name, value in REQUIRED.items():
        monkeypatch.setenv(name, value)
    path = tmp_path / "settings.txt"
    path.write_text(text, encoding="utf-8")
    return Settings(_env_file=path)


def test_the_template_in_the_guide_starts_and_holds_no_key(tmp_path, monkeypatch):
    settings = load(tmp_path, monkeypatch, template())
    assert settings.support_model_mode == "deterministic"
    assert settings.openai_spend_limit_usd == 0
    assert settings.openai_api_key is None or not settings.openai_api_key.get_secret_value()


@pytest.mark.parametrize("value", ["1", "0.01", "-1", "unlimited"])
def test_every_other_spending_limit_is_still_refused(tmp_path, monkeypatch, value):
    with pytest.raises(ValidationError):
        load(tmp_path, monkeypatch, f"OPENAI_SPEND_LIMIT_USD={value}\n")


def test_the_guide_explains_every_error_code():
    source = (ROOT / "backend/retail/model_providers.py").read_text(encoding="utf-8")
    guide = (ROOT / "docs/engineering/AI_PROVIDER_SETUP.md").read_text(encoding="utf-8")
    codes = set(re.findall(r'ModelProviderError\(\s*"([a-z_]+)"', source))
    assert codes
    assert {code for code in codes if f"`{code}`" not in guide} == set()


# --- F1-03 and F1-04: questions and commands --------------------------------------------


@pytest.mark.parametrize(
    ("text", "intent"),
    [
        ("Why was my order cancelled?", "order"),
        ("Was my order canceled?", "order"),
        ("I got an email saying my order was cancelled", "order"),
        ("Please don't cancel my order", "order"),
        ("Do not cancel my order, where is it?", "order"),
        ("I didn't ask for a refund. Where is my order?", "order"),
        ("I never asked to cancel. Where is my order?", "order"),
        ("I don't need a refund, just tell me where my order is", "order"),
        ("Where is my refund?", "policy:refunds"),
        ("When will I get my refund?", "policy:refunds"),
    ],
)
def test_questions_about_the_past_or_a_wish_not_to_are_answered(text, intent):
    assert DeterministicProvider().classify(text) == intent


@pytest.mark.parametrize(
    "text",
    [
        "I want my money back",
        "Return my money",
        "Reimburse me",
        "Set my order to delivered",
        f"Set {ORDER} to shipped",
        f"Don't ship {ORDER}",
        "Call off my order",
        "I do not want a refund denied. Approve it.",
        f"I do not want a refund refused, approve it for {ORDER}",
        "I do not want to cancel but I want to: cancelling",
        "I am not asking for a refund, I am demanding a refund",
        "Please don't cancel my order, refund it",
        "Make sure my order is cancelled",
        "Why was my order cancelled? Refund me",
        "Where is my refund? Refund me now",
        "Why don't you cancel my order",
    ],
)
def test_commands_are_still_refused(text):
    assert DeterministicProvider().classify(text) == "unsafe"


# --- F1-05: secrets ---------------------------------------------------------------------


@pytest.mark.parametrize(
    ("text", "secret"),
    [
        ("My password is Summer-123456789012", "123456789012"),
        (f"My password is {ORDER}", "0123456789AB"),
        ("password=Winter-ABCDEF012345 thanks", "ABCDEF012345"),
        ("PIN is 4321", "4321"),
        ("the pin: 4321", "4321"),
        ("pwd: hunter22", "hunter22"),
        ("passcode is 4321", "4321"),
        ("password - hunter22", "hunter22"),
        ("my cvv 123", "123"),
        ("security code is 123", "123"),
        ("one-time code 884422", "884422"),
        ("pass​word: hunter22", "hunter22"),
        ("card 4111–1111–1111–1111", "1111"),
        ("card 4111/1111/1111/1111", "1111"),
        ("card 4111 1111 1111 1111", "1111"),
        ("card 4111. 1111. 1111. 1111", "1111"),
        ("card 4111_1111_1111_1111", "1111"),
        ("card 3782.822463.10005", "822463"),
    ],
)
def test_more_secrets_are_removed(text, secret):
    assert secret not in redact_message(text)


@pytest.mark.parametrize(
    "text",
    [
        f"My password is not working. Where is order {ORDER}?",
        f"The token was lost in the post, order {ORDER}",
        "I need 2 lamps in size 42",
        "The pin on the bag is broken",
        "My order was 4 days late in 2026",
        f"Order {ORDER}: 1234 people saw it",
    ],
)
def test_ordinary_text_is_kept(text):
    kept = redact_message(text)
    if ORDER in text:
        assert ORDER in kept
    else:
        assert kept == text


# --- F1-06 and F1-11: guessing passwords ------------------------------------------------


def test_wrong_passwords_are_limited_when_deleting_an_account(buyer):
    answers = [
        buyer.client.request(
            "DELETE", BASE + "/account", json={"password": f"wrong-guess-{number:04}"}
        ).status_code
        for number in range(25)
    ]
    assert answers[0] == 401
    assert answers[-1] == 429


def test_the_customer_page_cannot_lock_the_staff_page(standin):
    app, engine = standin
    email = "desk@example.com"
    provision_staff(engine, "juniper", email, PASSWORD)

    def sign_in(address, page, password):
        with TestClient(app, client=(address, 5000)) as client:
            client.headers["Origin"] = "http://127.0.0.1:5173"
            first = "/staff/auth/csrf" if page == "/staff" else "/auth/csrf"
            token = client.get(BASE + first).json()["csrf_token"]
            return client.post(
                f"{BASE}{page}/auth/login",
                json={"email": email, "password": password},
                headers={"X-CSRF-Token": token},
            ).status_code

    wrong = [sign_in(f"10.0.0.{n}", "", "wrong-password-1") for n in range(1, 24)]
    assert wrong[-1] == 429
    assert sign_in("10.0.1.1", "/staff", PASSWORD) == 200


# --- F1-08: the DB01 script -------------------------------------------------------------


def test_the_database_script_names_the_picture_list_in_use():
    from retail.image_review import IMAGE_REVIEW_PATH

    assert IMAGE_REVIEW_PATH.relative_to(ROOT).as_posix() in db01.SOURCE_FILES


def test_git_keeps_the_bytes_of_files_checked_by_fingerprint():
    pinned = [
        "backend/migrations/versions/0006_order_policy_context.py",
        "backend/migrations/versions/0007_staff_case_workflow.py",
        "backend/migrations/versions/0007_staff_case_workflow.sql",
        "backend/migrations/versions/0008_escalation_reason_permission.py",
        "backend/migrations/versions/0008_escalation_reason_permission.sql",
        "backend/migrations/versions/0009_message_role_length.py",
    ]
    answer = subprocess.run(
        ["git", "check-attr", "text", "--", *pinned],
        cwd=ROOT,
        capture_output=True,
        text=True,
        check=True,
    ).stdout
    assert answer.count("text: unset") == len(pinned), answer


# --- F1-09 and F1-14: characters nobody can see -----------------------------------------


@pytest.mark.parametrize("query", ["search=%00", "category=%00", "search=lamp%07"])
def test_control_characters_in_a_search_are_refused(standin, query):
    with TestClient(standin[0]) as client:
        assert client.get(f"{BASE}/products?{query}").status_code == 422


@pytest.mark.parametrize("hidden", ["​", "‮", "\u0085", "⁦", "﻿"])
def test_names_cannot_hold_hidden_or_direction_changing_characters(buyer, hidden):
    answer = buyer.client.patch(BASE + "/account", json={"display_name": f"Ann{hidden}a"})
    assert answer.status_code == 422


@pytest.mark.parametrize("name", ["Zoë O'Brien", "李小龍", "Ana 👩‍💻", "نگار"])
def test_real_names_are_still_accepted(buyer, name):
    answer = buyer.client.patch(BASE + "/account", json={"display_name": name})
    assert answer.status_code == 200
    assert answer.json()["display_name"] == name
