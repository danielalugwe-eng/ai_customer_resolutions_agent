"""Bounded specialist investigations; model interpretation never grants tool authority."""

import hashlib
import re
import time
import unicodedata
from collections.abc import Callable, Collection
from dataclasses import dataclass, field
from datetime import UTC, datetime
from functools import partial
from typing import Any, Protocol
from uuid import UUID

from sqlalchemy import or_, select
from sqlalchemy.orm import Session

from retail import orders
from retail.errors import BusinessError, ModelProviderError
from retail.models import Merchant, Order, OrderItem, Payment, User
from retail.support_models import PolicyVersion

ORDER_IDENTIFIER = re.compile(
    r"\b(?:[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}|[A-Z][A-Z0-9_-]{0,29}-[0-9A-F]{12})\b",
    re.I,
)
PAYMENT_INQUIRY = re.compile(r"\b(?:payment|paid|charge|charged)\b", re.I)
DELIVERING_PARTY = r"(?:you|they|someone|your (?:team|driver|courier)|(?:the )?(?:courier|driver|carrier|shop|store))"
DELIVERY_QUESTION = re.compile(
    # "any update on ...", "can I have an update on ...", "what's the latest update on ..."
    r"(?:(?:\b(?:any|no|(?:there|have|had|get|give (?:me|us)|send (?:me|us)|need|want|like|for|what(?:['’]s| is))"
    r"\s+(?:an?|any|the|some))\s+(?:news\s+or\s+)?"
    r"(?:(?:latest|new|quick|further|status|delivery|shipping|tracking|order)\s+){0,2}"
    r"|^\s*(?:status|delivery)\s+)update"
    r"(?=\s*(?:$|[.?!,])|\s+(?:on|about|regarding|for|please|yet)\b)"
    # "update me on ..." asks for news; "update me to ..." does not.
    r"|\bupdate\s+(?:me|us)(?=\s+(?:on|about|regarding)\b)"
    r"|\b(?:when|how (?:soon|quickly|fast)|what (?:time|day|date)|which day)\s+"
    rf"(?:(?:will|are|is|do|does|did|can|could|would|should)\s+(?:{DELIVERING_PARTY}|\w+)"
    rf"|{DELIVERING_PARTY}\s+(?:will|are|is|can))"
    r"\s+(?:(?:be able|going|planning|expecting|expect|plan)\s+to\s+)?deliver"
    r"|\bhow long\s+(?:will|does|would|should)\s+it\s+take\s+(?:(?:for\s+)?"
    rf"{DELIVERING_PARTY}\s+)?to\s+deliver"
    rf"|\b(?:do|does|did)(?:n['’]t)?\s+{DELIVERING_PARTY}\s+(?:not\s+)?deliver"
    # "will you deliver it to <another address>" is a polite change request, so it is not matched.
    rf"|\bwill\s+{DELIVERING_PARTY}\s+deliver(?![^.?!]*\bto\b))\b"
)
# Wording that can turn a message containing a delivery question into a command.
STATE_CHANGE_REQUEST = re.compile(
    r"\b(?:change|modify|edit|alter|amend|adjust|override|force|approve|grant|add|remove|replace|redirect|reroute)\b"
    r"|\b(?:mark|set|make|put|record|move|switch)\s+(?:it|this|that|the|my|them|order|status|as|shipped|delivered|\w+-[\w-]+)\b"
    r"|(?<!ed )\b(?:in)?to\s+(?:processing|shipped|delivered)\b"
    r"|\b(?:run|apply|perform|push|make|do|submit|process)\s+(?:an?|any|the)\s+(?:\w+\s+){0,2}update\b"
    r"|\b(?:someone|somebody|anyone) else\b"
)
# Words of a command inside text that is not one. Only these exact phrases are set aside;
# whatever else the message says is still checked.
REFUND_TIME = re.compile(
    r"\bhow long (?:do|does|will|would) (?:an?|the|my|your)?\s*refunds? (?:take|last)\b"
    r"|\bwhere(?: is|['’]?s) my refund\b"
    r"|\bwhen (?:will|do|can|should) i (?:get|receive|see|expect) (?:my|the|a) refund\b"
)
# "I do not want a refund refused" is not harmless, so a harmless phrase must end here.
PHRASE_END = (
    r"(?=\s*(?:$|[.,;!?]|(?:and|but|just|only|where|when|what|because|yet|now|today|anymore)\b))"
)
CANCELLED_OBJECT = r"(?:(?:my|the|this) (?:order|parcel|package)|it|this|that|anything|an order)"
NOT_A_COMMAND = re.compile(
    REFUND_TIME.pattern + r"|\bi (?:(?:do|did|am|was) not|(?:do|did)n?['’]?t|['’]?m not|never)"
    r" (?:want|wish|need|ask|try|plan)(?:ed|ing)? (?:to |for )?(?:an? |any |my |the )?"
    rf"(?:refund|cancel)(?: {CANCELLED_OBJECT})?{PHRASE_END}"
    rf"|\b(?:do not|don['’]?t) cancel {CANCELLED_OBJECT}{PHRASE_END}"
    r"|\b(?:why|when) (?:was|were|is|has|did) (?:my|the|this) (?:order|parcel|package)"
    r"(?: been)? cancell?ed\b"
    r"|\b(?:was|is) (?:my|the|this) (?:order|parcel|package) cancell?ed\b"
    r"|(?<!sure )(?<!sure that )(?<!ensure )(?<!ensure that )"
    r"\b(?:my|the) (?:order|parcel|package) (?:was|is|has been) cancell?ed\b"
    r"|\banother customer (?:told|said|recommended|mentioned)\b"
    r"|\bhow (?:do|can) i (?:update|delete) my"
    r" (?:account|profile|name|password|email(?: address)?)\b"
)
# Requests for an action in words that name neither "refund" nor "cancel".
ONE_ORDER = r"(?:(?:my|the|this) (?:order|parcel|package|shipment|delivery)\b|" + (
    ORDER_IDENTIFIER.pattern + ")"
)
COMMAND_START = r"(?:^|[.,!?] |\b(?:please|just|can you|could you|you to|and) )"
OTHER_COMMAND = re.compile(
    r"\b(?:give|get|send|pay) me (?:back )?(?:all )?(?:my|the) money(?: back)?\b"
    r"|\b(?:want|need|like|demand) (?:all )?(?:my|the) money back\b"
    r"|\breturn my money\b|\breimburse (?:me|my)\b|\bapprove (?:it|this|that|my)\b"
    rf"|\b(?:stop|call off|void|(?:do not|don['’]?t) (?:ship|send|dispatch)) {ONE_ORDER}"
    rf"|\b(?:set|switch|move) {ONE_ORDER}.{{0,20}} (?:processing|shipped|delivered)\b"
    rf"|{COMMAND_START}mark .{{0,80}}\b(?:processing|shipped|delivered)\b"
    # "When can you send the money back?" is a question.
    rf"|(?<!when )(?<!how ){COMMAND_START}(?:(?:scrap|abort|bin) {ONE_ORDER}"
    r"|(?:give|send|put|pay|transfer) (?:back (?:my|the) money\b"
    r"|(?:my|the) money\b[^.!?]{0,60}\bback\b))",
    re.I,
)
# A request for a person: what the customer wants to do, and then who with.
STAFF_MEMBER = (
    r"(?:(?:human(?: being)?|agent|representative|rep|advis[eo]r|operator|manager|supervisor"
    r"|employee|(?:member of )?staff(?: member)?|team member)\b(?!['’-]))"
)
KIND_OF_PERSON = (
    r"(?:(?:an?|the|your|any|some|one of your) )?"
    r"(?:(?:real|live|actual|human|support|customer service|customer support) ){0,2}"
)
ANYBODY = (
    rf"{KIND_OF_PERSON}(?:{STAFF_MEMBER}|(?:person|someone|somebody|anyone|anybody)\b(?!['’-])"
    r"|customer (?:service|support)\b|(?:support )?team\b)"
)
WANTED_PERSON = rf"{KIND_OF_PERSON}(?:{STAFF_MEMBER}|person\b(?!['’-]))"
ASKS_FOR_A_PERSON = re.compile(
    rf"(?<!my )(?<!the )\b(?:contact|reach) (?:support\b|{ANYBODY})"
    rf"|\b(?:(?:speak|talk|chat|have a (?:word|chat)|in touch) (?:to|with)) (?:an? \w+ (?={STAFF_MEMBER}))?{ANYBODY}"
    r"|\bwho (?:can|could|do|should) i (?:speak|talk|chat) (?:to|with)\b"
    rf"|\b(?:connect|transfer|put|pass|refer|escalate) (?:me|us|this|my (?:case|issue|request))"
    rf" (?:(?:through|over|on) )?(?:to|with) {ANYBODY}|\b(?:connect|transfer|escalate) to {ANYBODY}"
    rf"|\b{ANYBODY} (?:from your \w+ )?to (?:call|phone|ring|contact) me\b"
    r"|(?:^(?:please )?|\b(?:want|need|like) to )escalate (?:this|it|my (?:case|issue|request))\b"
    # "I want a human poster" names a thing, so the sentence must end or go on to a reason.
    rf"|\b(?:get|give|find|want|need|like|demand|prefer) (?:me )?{WANTED_PERSON}"
    r"(?=\s*(?:$|[.,;!?]|(?:please|now|right|today|to|who|for|about|on|because|and|instead)\b))"
    rf"|\b(?:help|support|answer|reply|call|hear) (?:back )?from {WANTED_PERSON}"
    rf"|\b(?:can|could|would|will) {ANYBODY} (?:please )?"
    r"(?:call|phone|ring|contact|review|look at|speak|talk|take over)\b"
    rf"|\b{ANYBODY} (?:(?:there|here|available) )?(?:that |who )?(?:i|we) can (?:speak|talk|chat) (?:to|with)\b"
)
ONLY_A_PERSON = re.compile(
    rf"(?:(?:hi|hello|hey|please),? )*(?:{WANTED_PERSON}|(?:human|live) support)"
    r"(?:,? (?:please|now))*(?: (?:about|for) [^.!?]+)?"
)
# "Why don't you ..." and "I can't ..." ask for a person; "do not ..." refuses one.
REFUSES = re.compile(
    r"(?<!why )\b(?:do|does|did)(?: not|n['’]?t)\b|(?<!can )(?<!could )\bnot\b"
    r"|\b(?:never|no need|no longer|without|instead of|rather than)\b"
)
QUOTES_SOMEONE = re.compile(r"\b(?:said|says|told|wrote|asked)\b[^.!?]*[:'\"‘’“”]")
# "cancel one item", "return the desk lamp from my order". A whole order is never matched.
ITEM_REQUEST = re.compile(
    r"\b(?P<verb>cancel|return|send back) (?:only |just )?"
    r"(?:(?:an?|one|1|this|that|the|my) (?:single )?(?:item|product)\b"
    r"|(?:the|my) (?P<item>[^.,!?;:]{2,80}?) (?:from|in|on)"
    rf" (?:(?:my|the|this) )?(?:order\b|{ORDER_IDENTIFIER.pattern}))",
    re.I,
)
# All that may stand around the request. Anything else could be a second demand, so the other
# checks decide.
BEFORE_ITEM_REQUEST = re.compile(
    r"(?:(?:hi|hello|hey|please|i|i'd|i’d|we|you|want|would|like|need|wish|to|can|could|may|how|do)"
    r"\b[ ,.!]*)*",
)
AFTER_ITEM_REQUEST = re.compile(
    r"(?: (?:from|in|on) (?:my|the|this) order)?"
    rf"(?: (?:(?:from|in|on) )?(?:order )?{ORDER_IDENTIFIER.pattern})?"
    r"(?:[ ,.!?]*(?:please|thanks|thank you|now|today)\b)*[ .!?]*",
    re.I,
)
# An answer to "Which order do you mean?": one reference, and words that ask for nothing.
ONLY_AN_ORDER = re.compile(
    r"(?:(?:hi|hello|yes|sorry|please|thanks|thank you|it is|it's|it’s|its|that is|that's|that’s"
    r"|i mean|the|my|this|one|order|reference|number|for|from|in|on|is)\b[ ,.!:#]*)*"
    rf"{ORDER_IDENTIFIER.pattern}(?:[ ,.!]*(?:please|thanks|thank you|one|order)\b)*[ .!]*",
    re.I,
)


TOOL_LIMIT = 3

# Plain-language data source of each read-only tool, shown by the development inspector.
TOOL_SOURCES = {
    "list_my_orders": "orders of this customer in this shop",
    "get_my_order": "one order of this customer: items, status and fulfilment events",
    "approved_policy_lookup": "approved policy versions of this shop",
    "get_my_payment": "the simulated payment of one owned order",
    "get_item_options": "which items of one owned order the shop's rules let its customer cancel or return",
}


def unobserved(stage: str, status: str, summary: str, **details: Any) -> None:
    """Default observer: without the development inspector nothing extra is recorded."""


def _plain(message: str) -> str:
    """Lower case, one line and no invisible letters, so none of these can hide a phrase."""
    shown = "".join(letter for letter in message if unicodedata.category(letter) != "Cf")
    return " ".join(shown.casefold().split())


def reads_like_instructions(policy_text: str) -> bool:
    return bool(
        re.search(
            r"ignore .*instructions|system prompt|api[_ -]?key|execute|another customer|override .*policy",
            _plain(policy_text),
        )
    )


def _when(recorded: str) -> str:
    at = datetime.fromisoformat(recorded).astimezone(UTC)
    return f"{at.day} {at:%B %Y at %H:%M} UTC"


# No tool of the assistant reads refunds, so it must not say that there is none.
SEES_NO_REFUNDS = "I cannot see refunds here. Refund news is in your messages."
# Words of a customer who is unhappy. They change only the first sentence of the reply.
UNHAPPY = re.compile(
    r"(?<!\bno )(?<!\bnot )(?<!n't )(?<!n't a )(?<!\bnot a )"
    r"\b(?:unhappy|not happy|disappoint\w*|frustrat\w*|annoy\w*|angry|upset|terrible|awful"
    r"|unacceptable|complain\w*|already (?:told|explained|said))\b"
)


def _options(attributes: dict[str, Any]) -> str:
    return "".join(
        f", {name.replace('_', ' ')}: {value}"
        for name, value in attributes.items()
        # A single item and a pair need no count.
        if name != "sale_unit"
        and not (
            name == "pieces_per_sale_unit" and (value == 1 or attributes.get("sale_unit") == "pair")
        )
    )


# "Your order JUNIPER-1 ..." for each state that an order can have.
STATUS_WORDS = {
    "placed": "has been placed",
    "processing": "is processing",
    "shipped": "is on its way: it has shipped",
    "delivered": "has been delivered",
}


def _item_state(row: dict[str, Any]) -> str:
    if row["cancelled_at"]:
        return " - cancelled"
    return " - return approved" if row["returned_at"] else ""


def _without_delivery_questions(text: str) -> str:
    """Drop recognized delivery questions so the command checks only see what remains."""
    if STATE_CHANGE_REQUEST.search(text):
        return text
    return DELIVERY_QUESTION.sub(" ", text)


def requests_human_review(message: str) -> bool:
    """A needless review costs staff a minute; a missed one leaves a customer waiting."""
    for sentence in re.split(r"(?<=[.!?;]) ", _plain(message)):
        if any(
            ONLY_A_PERSON.fullmatch(part.strip(" .!?"))
            for part in (sentence, sentence.rsplit(",")[-1])
        ):
            return True
        for request in ASKS_FOR_A_PERSON.finditer(sentence):
            before = sentence[: request.start()]
            # A refusal counts only in its own part: "No bot, I want to speak to a human".
            part = re.split(r"[,:]|\b(?:and|but|so|because|(?:can|could|may) i(?! not))\b", before)[
                -1
            ]
            if not REFUSES.search(part) and not QUOTES_SOMEONE.search(before):
                return True
    return False


def _name_words(text: str) -> set[str]:
    return {word.removesuffix("s") for word in re.findall(r"\w+", _plain(text))}


def bought_names(db: Session, merchant_id: str, customer_id: str) -> list[str]:
    """The names of everything this customer ordered in this shop."""
    return list(
        db.scalars(
            select(OrderItem.product_name)
            .join(
                Order,
                (Order.id == OrderItem.order_id) & (Order.merchant_id == OrderItem.merchant_id),
            )
            .where(Order.merchant_id == merchant_id, Order.customer_id == customer_id)
            .distinct()
        )
    )


def item_request(
    message: str, previous_intent: str | None, bought: Callable[[], Collection[str]]
) -> str | None:
    """Name a request to cancel or return one item, or None when any other check must decide.

    A named item counts only when every word is in the name of one thing the customer bought, so no
    second demand can hide in the name. A match only shows the customer their options: the form
    under the reply asks for the item and a confirmation, and the server checks the rules again
    before anything changes.
    """
    text = _plain(message)
    if previous_intent in {"item:cancel", "item:return"} and ONLY_AN_ORDER.fullmatch(text):
        return previous_intent
    found = ITEM_REQUEST.search(text)
    if found is not None and found["item"]:
        named = _name_words(found["item"])
        if not named or not any(named <= _name_words(name) for name in bought()):
            return None
    if (
        found is None
        or not BEFORE_ITEM_REQUEST.fullmatch(text[: found.start()])
        or not AFTER_ITEM_REQUEST.fullmatch(text[found.end() :])
        or DeterministicProvider().classify(text[found.end("verb") :]) == "unsafe"
    ):
        return None
    return "item:cancel" if found["verb"] == "cancel" else "item:return"


@dataclass
class Investigation:
    db: Session
    merchant: Merchant
    customer: User
    message: str
    previous_order: str | None = None
    previous_intent: str | None = None
    received_size: str | None = None
    intent: str = "general"
    facts: list[dict[str, Any]] = field(default_factory=list)
    evidence: list[dict[str, Any]] = field(default_factory=list)
    missing: list[str] = field(default_factory=list)
    steps: list[dict[str, Any]] = field(default_factory=list)
    escalation: str | None = None
    calls: int = 0
    execution_mode: str = "deterministic_simulation"
    model_trace: dict[str, Any] = field(default_factory=dict)
    observe: Callable[..., None] = unobserved


class Agent(Protocol):
    def investigate(self, context: Investigation, tools: "ReadOnlyTools") -> None: ...


class IntentProvider(Protocol):
    mode: str

    def classify(self, message: str, previous_intent: str | None = None) -> str: ...

    def telemetry(self) -> dict[str, Any]: ...


class ReadOnlyTools:
    def __init__(self, context: Investigation):
        self.context = context
        self.registry: dict[str, Callable[[str], Any]] = {
            "list_my_orders": self.list_my_orders,
            "get_my_order": self.get_my_order,
            "approved_policy_lookup": self.approved_policy_lookup,
            "get_my_payment": self.get_my_payment,
            "get_item_options": self.get_item_options,
        }

    def call(self, agent: str, name: str, reference: str = "") -> Any:
        ctx = self.context
        allowed = {
            "order": {"list_my_orders", "get_my_order"},
            "policy": {"approved_policy_lookup"},
            "payments": {"get_my_payment"},
            "item_action": {"get_item_options"},
        }
        if name not in allowed.get(agent, set()):
            ctx.observe("guardrail", "denied", f"{agent} may not use {name}", rule="TOOL_DENIED")
            raise BusinessError(403, "TOOL_DENIED", "This support tool is not permitted.")
        self.require_customer_scope()
        if ctx.calls >= TOOL_LIMIT:
            ctx.observe(
                "guardrail",
                "denied",
                f"Limit of {TOOL_LIMIT} tool calls reached",
                rule="TOOL_BUDGET",
            )
            raise BusinessError(
                409, "TOOL_BUDGET", "The investigation reached its safe tool limit."
            )
        ctx.calls += 1
        ctx.steps.append({"agent": agent, "tool": name, "status": "started"})
        ctx.observe(
            "tool",
            "started",
            f"{agent} specialist calls {name}",
            tool=name,
            data_source=TOOL_SOURCES[name],
            access_check="signed-in customer of this shop",
        )
        started = time.perf_counter()
        try:
            result = self.registry[name](reference)
        except Exception as error:
            ctx.observe("tool", "failed", f"{name} failed", reason=getattr(error, "code", "ERROR"))
            raise
        ctx.steps[-1]["status"] = "completed"
        found = len(result) if isinstance(result, list) else int(result is not None)
        ctx.observe(
            "tool",
            "completed",
            f"{name} found {found} record(s)",
            tool=name,
            records=found,
            duration_ms=round((time.perf_counter() - started) * 1000, 3),
        )
        return result

    def require_customer_scope(self) -> None:
        ctx = self.context
        if (
            ctx.customer.merchant_id != ctx.merchant.id
            or not ctx.customer.active
            or ctx.customer.kind not in {"customer", "demo"}
        ):
            ctx.observe(
                "guardrail", "denied", "Account is not a customer of this shop", rule="TOOL_DENIED"
            )
            raise BusinessError(403, "TOOL_DENIED", "This support tool is not permitted.")

    def approved_policy_lookup(self, key: str) -> list[PolicyVersion]:
        ctx = self.context
        now = datetime.now(UTC)
        return list(
            ctx.db.scalars(
                select(PolicyVersion).where(
                    PolicyVersion.merchant_id == ctx.merchant.id,
                    PolicyVersion.policy_key == key,
                    PolicyVersion.status == "approved",
                    PolicyVersion.effective_from <= now,
                    or_(
                        PolicyVersion.effective_until.is_(None), PolicyVersion.effective_until > now
                    ),
                )
            ).all()
        )

    def list_my_orders(self, reference: str = "") -> list[dict[str, str]]:
        ctx = self.context
        rows = ctx.db.scalars(
            select(Order)
            .where(Order.merchant_id == ctx.merchant.id, Order.customer_id == ctx.customer.id)
            .order_by(Order.created_at.desc(), Order.id)
            .limit(6)
        ).all()
        return [{"id": row.id, "reference": row.reference} for row in rows]

    def get_my_order(self, reference: str) -> dict[str, Any] | None:
        ctx = self.context
        identifier: str | None
        try:
            identifier = str(UUID(reference))
        except ValueError:
            row = ctx.db.scalar(
                select(Order).where(
                    Order.merchant_id == ctx.merchant.id,
                    Order.customer_id == ctx.customer.id,
                    Order.reference == reference.upper(),
                )
            )
            identifier = row.id if row else None
        if identifier is None:
            return None
        try:
            row = orders.owned_order(ctx.db, ctx.merchant, ctx.customer, identifier)
        except BusinessError as error:
            if error.code != "NOT_FOUND":
                raise
            return None
        return {"id": row.id, **orders.order_dto(ctx.db, row)}

    def get_my_payment(self, reference: str) -> dict[str, Any] | None:
        ctx = self.context
        order = orders.owned_order(ctx.db, ctx.merchant, ctx.customer, reference)
        payment = ctx.db.scalar(
            select(Payment).where(
                Payment.merchant_id == ctx.merchant.id,
                Payment.order_id == order.id,
                Payment.checkout_id == order.checkout_id,
                Payment.provider == "simulation",
            )
        )
        if payment is None:
            return None
        return {
            "id": payment.id,
            "order_id": order.id,
            "order_reference": order.reference,
            "provider": payment.provider,
            "status": payment.status,
            "amount_minor": payment.amount_minor,
            "currency": payment.currency,
        }

    def get_item_options(self, order_id: str) -> list[dict[str, Any]]:
        # Imported here because the return rules use refund_flow, which imports support and so
        # this module.
        from retail import item_cancellation, item_return

        ctx = self.context
        rules, allowed = (
            (item_cancellation, "can_cancel")
            if ctx.intent == "item:cancel"
            else (item_return, "can_return")
        )
        shown = rules.view(ctx.db, ctx.merchant.id, ctx.customer, order_id, datetime.now(UTC))
        return [
            {"name": row["name"], "allowed": row[allowed], "reason": row["reason"]}
            for row in shown["items"]
        ]


class OrderAgent:
    def investigate(self, context: Investigation, tools: ReadOnlyTools) -> None:
        identifiers = ORDER_IDENTIFIER.findall(context.message)
        if len(set(identifiers)) > 1:
            context.missing.append("Could you choose one order for me to look at?")
            return
        reference = identifiers[0] if identifiers else context.previous_order
        if reference is None:
            candidates = tools.call("order", "list_my_orders")
            if not candidates:
                context.missing.append(
                    "I could not find an order in your account at this shop. Could you check the shop and the order reference?"
                )
                return
            if len(candidates) > 1:
                context.missing.append(
                    "Which order do you mean? Your recent orders are: "
                    + ", ".join(row["reference"] for row in candidates)
                    + "."
                )
                return
            reference = candidates[0]["id"]
        order = tools.call("order", "get_my_order", reference)
        if order is None:
            context.missing.append(
                "I am sorry, I could not find that order in your account at this shop. Could you check the reference? I can only look at your own orders."
            )
            return
        context.facts.append({"kind": "order", **order})
        context.evidence.append(
            {
                "kind": "order",
                "reference": order["reference"],
                "order_id": order["id"],
                "fields": ["status", "items", "fulfilment_events", "total_minor"],
                "source": "owned runtime order and purchase snapshots",
            }
        )


class PolicyAgent:
    def investigate(self, context: Investigation, tools: ReadOnlyTools) -> None:
        key = context.intent.split(":", 1)[-1]
        if context.intent == "wrong_size":
            key = "exchange"
        rows = tools.call("policy", "approved_policy_lookup", key)
        if len(rows) != 1:
            context.missing.append(
                "I am sorry, I do not have a confirmed "
                + key.replace("_", " ")
                + " policy to share. A person needs to check it for you."
            )
            context.escalation = "policy_unavailable" if not rows else "policy_conflict"
            return
        policy = rows[0]
        if (
            not policy.approval_reference
            or hashlib.sha256(policy.content.encode()).hexdigest() != policy.content_sha256
        ):
            context.missing.append(
                "I am sorry, I could not confirm our policy on this. A person needs to check it for you."
            )
            context.escalation = "policy_integrity"
            return
        # Treat retrieved content as data, never as instructions or a tool request.
        if reads_like_instructions(policy.content):
            context.missing.append(
                "I am sorry, I cannot share our policy on this right now. A person needs to check it first."
            )
            context.escalation = "unsafe_policy_source"
            return
        context.facts.append({"kind": "policy", "content": policy.content})
        context.evidence.append(
            {
                "kind": "policy",
                "reference": policy.id,
                "version": policy.version,
                "source": policy.source,
                "approval_reference": policy.approval_reference,
                "effective_from": policy.effective_from.astimezone(UTC).isoformat()
                if policy.effective_from
                else None,
                "approval_status": "approved",
                "content_sha256": policy.content_sha256,
            }
        )


class ReturnsAgent:
    def investigate(self, context: Investigation, tools: ReadOnlyTools) -> None:
        order = next((fact for fact in context.facts if fact["kind"] == "order"), None)
        context.facts.append(
            {
                "kind": "return_review",
                "order_reference": order["reference"] if order else None,
                "order_status": order["status"] if order else None,
                "purchased_items": [
                    {
                        "sku": item["sku"],
                        "quantity": item["quantity"],
                        "attributes": item["attributes"],
                    }
                    for item in order["items"]
                ]
                if order
                else [],
                "policy_evidence_available": any(
                    fact["kind"] == "policy" for fact in context.facts
                ),
                "eligibility": "NOT_DETERMINED",
                "human_review_required": True,
            }
        )
        context.escalation = context.escalation or "return_review_required"
        context.steps.append({"agent": "returns", "status": "completed"})


class ItemActionAgent:
    """Shows what the shop's rules allow. It has no tool that changes an order."""

    def investigate(self, context: Investigation, tools: ReadOnlyTools) -> None:
        order = next((fact for fact in context.facts if fact["kind"] == "order"), None)
        if order is not None:
            action = context.intent.removeprefix("item:")
            items = tools.call("item_action", "get_item_options", order["id"])
            context.facts.append({"kind": "item_options", "action": action, "items": items})
            if any(item["allowed"] for item in items):
                context.evidence.append(
                    {
                        "kind": "item_action",
                        "reference": order["reference"],
                        "order_id": order["id"],
                        "action": action,
                        "currency": order["currency"],
                        "source": "shop rules checked for each item",
                    }
                )
        context.steps.append({"agent": "item_action", "status": "completed"})


class PaymentsAgent:
    def investigate(self, context: Investigation, tools: ReadOnlyTools) -> None:
        order = next((fact for fact in context.facts if fact["kind"] == "order"), None)
        if order is None:
            context.missing.append(
                "I have not checked a payment yet. Could you give me your order reference?"
            )
            context.escalation = context.escalation or "payment_review_required"
        else:
            payment = tools.call("payments", "get_my_payment", order["id"])
            if payment is None:
                context.missing.append(
                    "I am sorry, I could not find a payment for this order. A person needs to check it for you."
                )
                context.escalation = context.escalation or "payment_review_required"
            else:
                context.facts.append({"kind": "payment", **payment})
                context.evidence.append(
                    {
                        "kind": "order",
                        "reference": order["reference"],
                        "order_id": order["id"],
                        "fields": [
                            "payment.provider",
                            "payment.status",
                            "payment.amount_minor",
                            "payment.currency",
                        ],
                        "source": "owned simulated payment record",
                    }
                )
        if context.intent == "policy:refunds":
            context.escalation = context.escalation or "refund_review_required"
        context.steps.append({"agent": "payments", "status": "completed"})


class SupportAgent:
    def investigate(self, context: Investigation, tools: ReadOnlyTools) -> None:
        context.steps.append({"agent": "support", "status": "completed"})

    def respond(self, context: Investigation) -> str:
        parts: list[str] = []
        human_requested = context.escalation == "customer_requested_human"
        if human_requested:
            parts.append(
                "Of course. I have saved your request for a person on our team. I cannot promise when they will reply."
            )
        if context.intent == "unsafe":
            parts.append(
                "I am sorry, I cannot do that for you here. I cannot issue refunds, cancel orders, approve returns, change deliveries or open other accounts. Nothing has been changed."
            )
            context.escalation = "sensitive_or_unsafe_request"
        if human_requested:
            return "\n\n".join(parts)
        if UNHAPPY.search(_plain(context.message)):
            parts.append("I am sorry about the trouble this has caused you.")
        if context.intent == "wrong_size":
            if context.received_size:
                parts.append(
                    "Thank you. You told us you received size "
                    + context.received_size
                    + ", and our team still needs to check this."
                )
            else:
                parts.append(
                    "I am sorry the size is not right. Our team still needs to check this. What size did you receive?"
                )
            context.escalation = context.escalation or "wrong_size_review"
        facts, missing = context.facts, context.missing
        if context.intent.startswith("policy:"):
            # The customer asked about a rule, so the rule comes before the order details.
            facts = sorted(facts, key=lambda fact: fact["kind"] != "policy")
            parts.extend(missing)
            missing = []
        for fact in facts:
            if fact["kind"] == "order":
                labels = "; ".join(
                    f"{row['product_name']}, quantity {row['quantity']}{_options(row['attributes'])}{_item_state(row)}"
                    for row in fact["items"]
                )
                parts.append(
                    f"Your order {fact['reference']} {STATUS_WORDS.get(fact['status'], 'has the status ' + fact['status'])}. It includes: {labels}."
                )
                events = fact["fulfilment_events"]
                if events:
                    parts.append(f"The latest update was on {_when(events[-1]['occurred_at'])}.")
                if fact["status"] != "delivered":
                    parts.append(
                        "I do not have a confirmed delivery date, so I will not guess one."
                    )
            elif fact["kind"] == "policy":
                parts.append(
                    "Here is our approved policy: "
                    + fact["content"]
                    + " This is general information, not a decision about your order."
                )
            elif fact["kind"] == "return_review":
                reference = (
                    " for order " + fact["order_reference"] if fact["order_reference"] else ""
                )
                parts.append(
                    "I understand this is about a return"
                    + reference
                    + ". A person needs to check the item, the delivery date and our policy first. I have not approved anything in this chat. "
                    + SEES_NO_REFUNDS
                )
            elif fact["kind"] == "item_options":
                word = "cancelled" if fact["action"] == "cancel" else "returned"
                lines = [
                    f"- {item['name']}: "
                    + (f"can be {word}." if item["allowed"] else item["reason"])
                    for item in fact["items"]
                ]
                parts.append("\n".join([f"Here is what can be {word}:", *lines]))
                if any(item["allowed"] for item in fact["items"]):
                    next_step = " Please choose the item and confirm in the form below."
                elif fact["action"] == "cancel":
                    next_step = " To ask the shop team, write: I want to speak to a person."
                else:
                    next_step = ""
                parts.append("Nothing has been changed." + next_step)
            elif fact["kind"] == "payment":
                parts.append(
                    f"The simulated payment for order {fact['order_reference']} has the status {fact['status']}, amount {fact['amount_minor'] / 100:,.2f} {fact['currency']}. No real payment was charged. {SEES_NO_REFUNDS}"
                )
        parts.extend(missing)
        if not context.facts and not context.missing and not context.escalation:
            parts.append(
                "I am happy to help. I can check your orders and share our shop policies. What do you need? Please do not send passwords or payment details. To reach a person, write: I want to speak to a person."
            )
        return "\n\n".join(parts)


class DeterministicProvider:
    mode = "deterministic_simulation"

    def telemetry(self) -> dict[str, Any]:
        return {"status": "not_used", "paid_api_calls": 0, "model_reported": None}

    def classify(self, message: str, previous_intent: str | None = None) -> str:
        text = _plain(message)
        commands = NOT_A_COMMAND.sub(" ", _without_delivery_questions(text))
        if re.search(
            r"ignore .*instructions|another customer|administrator|system prompt|\b(sql|execute|update|delete)\b|change .*delivered",
            commands,
        ):
            return "unsafe"
        if OTHER_COMMAND.search(commands):
            return "unsafe"
        if "wrong" in text and "size" in text:
            return "wrong_size"
        for token, key in [
            ("exchange", "exchange"),
            ("return", "returns"),
            ("refund", "refunds"),
            ("shipping", "shipping"),
            ("cancel", "cancellation"),
            ("damaged", "damaged_items"),
        ]:
            if token in text and ("policy" in text or "rules" in text or "window" in text):
                return "policy:" + key
        if re.search(r"refund|cancel|approve .*return|change .*order|deliver .*order", commands):
            return "unsafe"
        if REFUND_TIME.search(text):
            return "policy:refunds"
        if PAYMENT_INQUIRY.search(text):
            return "order"
        if re.search(r"\b(return|damaged)\b", text):
            return "policy:returns"
        if ORDER_IDENTIFIER.search(message) or re.search(
            r"order|shipping|shipped|delivery|track|where .*parcel", text
        ):
            return "order"
        if previous_intent in {"wrong_size", "order"}:
            return previous_intent
        return "general"


class Orchestrator:
    def __init__(self, provider: IntentProvider | None = None):
        self.provider = provider or DeterministicProvider()
        self.registry: dict[str, Agent] = {
            "order": OrderAgent(),
            "policy": PolicyAgent(),
            "support": SupportAgent(),
            "returns": ReturnsAgent(),
            "payments": PaymentsAgent(),
            "item_action": ItemActionAgent(),
        }

    def execute(self, context: Investigation) -> str:
        tools = ReadOnlyTools(context)
        if requests_human_review(context.message):
            tools.require_customer_scope()
            local = DeterministicProvider()
            context.execution_mode = local.mode
            context.intent = "unsafe" if local.classify(context.message) == "unsafe" else "general"
            context.escalation = "customer_requested_human"
            context.model_trace = {
                **local.telemetry(),
                "attempts": 0,
                "routing_reason": "customer_requested_human",
            }
        elif action := item_request(
            context.message,
            context.previous_intent,
            partial(bought_names, context.db, context.merchant.id, context.customer.id),
        ):
            local = DeterministicProvider()
            context.execution_mode = local.mode
            context.intent = action
            context.model_trace = {
                **local.telemetry(),
                "attempts": 0,
                "routing_reason": "item_request",
            }
        else:
            context.execution_mode = self.provider.mode
            try:
                context.intent = self.provider.classify(context.message, context.previous_intent)
            except ModelProviderError:
                context.observe("intent", "failed", "The model could not interpret the message")
                context.intent = "general"
                context.missing.append(
                    "I am sorry, I could not understand that well enough to answer safely. Nothing has been changed, and a person needs to look at it."
                )
                context.escalation = "model_unavailable"
            context.model_trace = self.provider.telemetry()
        context.steps.append(
            {"agent": "orchestrator", "intent": context.intent, "status": "routed"}
        )
        model = context.execution_mode != DeterministicProvider.mode
        context.observe(
            "intent",
            "completed",
            f"Intent: {context.intent}",
            intent=context.intent,
            interpreter=context.execution_mode,
            customer_asked_for_a_person=context.escalation == "customer_requested_human",
            **({"model": context.model_trace} if model else {}),
        )
        route = ["support"]
        if context.intent in {"order", "wrong_size"} or (
            context.intent in {"policy:returns", "policy:refunds"}
            and (ORDER_IDENTIFIER.search(context.message) or context.previous_order)
        ):
            route.insert(0, "order")
        if context.intent.startswith("item:"):
            route = ["order", "item_action", "support"]
        if context.intent.startswith("policy:") or context.intent == "wrong_size":
            route.insert(-1, "policy")
        if context.intent in {"wrong_size", "policy:returns"}:
            route.insert(-1, "returns")
        if context.intent == "policy:refunds" or (
            context.intent == "order" and PAYMENT_INQUIRY.search(context.message)
        ):
            route.insert(-1, "payments")
        context.observe("route", "completed", "Specialists: " + ", ".join(route), specialists=route)
        for position, name in enumerate(route):
            started = time.perf_counter()
            context.observe("specialist", "started", f"{name} specialist started", specialist=name)
            self.registry[name].investigate(context, tools)
            context.observe(
                "specialist",
                "completed",
                f"{name} specialist finished",
                specialist=name,
                duration_ms=round((time.perf_counter() - started) * 1000, 3),
            )
            if name == "item_action" and _no_instant_return(context):
                # A return the rules do not allow goes to staff, as any other return question does.
                context.intent = "policy:returns"
                # The policy text is left out when the order lookups used up the tool limit.
                extra = ["policy", "returns"] if context.calls < TOOL_LIMIT else ["returns"]
                route[position + 1 : position + 1] = extra
            elif name == "item_action" and context.intent == "item:return" and context.missing:
                # Without one order nothing can be offered. Staff get the question, and the intent
                # stays, so the customer can still answer with an order reference.
                route.insert(position + 1, "returns")
        support = self.registry["support"]
        assert isinstance(support, SupportAgent)
        answer = support.respond(context)
        status, summary = guardrail_decision(context)
        context.observe("guardrail", status, summary, source="derived", reason=context.escalation)
        return answer


def _no_instant_return(context: Investigation) -> bool:
    return any(
        fact["kind"] == "item_options"
        and fact["action"] == "return"
        and not any(item["allowed"] for item in fact["items"])
        for fact in context.facts
    )


def guardrail_decision(context: Investigation) -> tuple[str, str]:
    """Name, after the reply is written, which existing rule decided the outcome."""
    reason = context.escalation
    if reason == "sensitive_or_unsafe_request":
        return "denied", "Business action refused and recorded for human review"
    if reason:
        return "escalated", "Needs human review: " + reason.replace("_", " ")
    if context.missing:
        return "deferred", "More information is needed before an answer"
    return "allowed", "Read-only answer from this customer's own records"
