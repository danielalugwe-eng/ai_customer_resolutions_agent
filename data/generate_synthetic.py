"""Reproducible fictional preparation fixtures, not application implementation."""
from pathlib import Path
import hashlib
import json
import random
import uuid

ROOT = Path(__file__).resolve().parent
SEED = 20261110
NOW = "2026-11-10T12:00:00Z"
NAMESPACE = uuid.UUID("9b9fc150-31bd-45e5-9607-2ec631200e12")


def identity(value):
    return str(uuid.uuid5(NAMESPACE, value))


def build():
    rng = random.Random(SEED)
    tables = {}

    def add(table, key, merchant, **fields):
        row = {"id": identity(key), "merchant_id": merchant, "source_kind": "synthetic", **fields}
        tables.setdefault(table, []).append(row)
        return row["id"]

    for m in range(2):
        merchant = identity(f"merchant-{m}")
        add("merchants",f"merchant-{m}",merchant,name=["Juniper General Demo", "Harbor Retail Demo"][m])
        customers = [add("customers",f"customer-{m}-{c}",merchant,display_name=f"Fictional Customer {m}-{c}",email=f"customer-{m}-{c}@example.invalid") for c in range(3)]
        staff = add("staff",f"staff-{m}",merchant,role="refund_approver",email=f"staff-{m}@example.invalid")
        policy = add("policies",f"policy-{m}",merchant,name="Fixture-only returns and cancellations")
        version = add("policy_versions",f"policy-version-{m}",merchant,policy_id=policy,version=1,status="published_in_fixture_only",effective_at="2026-10-01T00:00:00Z",rules={"return_window_days":30,"cancel_until":"processing","refund_requires_human":True},owner_approved=False,warning="Scenario parameters only. Not adopted business rules.")
        add("policy_approvals",f"policy-approval-{m}",merchant,policy_version_id=version,actor_id=staff,scope="fictional_fixture_only",approved_at="2026-09-30T00:00:00Z")
        variants = []
        for p,(name,category,price) in enumerate([("Juniper Laptop","electronics",89900),("Harbor Headphones","accessories",7900),("Linen Shirt","clothing",4200),("Countertop Blender","home_goods",6900)]):
            product = add("products",f"product-{m}-{p}",merchant,name=name,category=category)
            variant = add("product_variants",f"variant-{m}-{p}",merchant,product_id=product,sku=f"DEMO-{m}-{p}",attributes={"color":"slate","size":"M" if p==2 else "standard"},catalogue_price_cents=price+100,currency="USD",image_status="awaiting_asset_level_license_verification")
            variants.append((variant,price))
            add("inventory",f"inventory-{m}-{p}",merchant,variant_id=variant,on_hand=50+rng.randint(0,10),reserved=0)
        cart = add("carts",f"cart-{m}",merchant,customer_id=customers[0],status="active")
        add("cart_items",f"cart-item-{m}",merchant,cart_id=cart,variant_id=variants[2][0],quantity=1)
        for o,status in enumerate(["processing","delivered","shipped"]):
            placed = "2026-11-01T09:00:00Z"
            order = add("orders",f"order-{m}-{o}",merchant,customer_id=customers[o],status=status,placed_at=placed,currency="USD",policy_version_id=version,reference=f"DEMO-{m}-{o}")
            chosen = variants[:2] if o==0 else [variants[3] if o==1 else variants[2]]
            total = sum(price for _,price in chosen)
            item_ids=[]
            for i,(variant,price) in enumerate(chosen):
                item_ids.append(add("order_items",f"order-item-{m}-{o}-{i}",merchant,order_id=order,variant_id=variant,quantity=1,purchase_price_cents=price,status=status,cancelled_quantity=0))
            payment = add("payments",f"payment-{m}-{o}",merchant,order_id=order,amount_cents=total,status="captured",provider="simulation",captured_at="2026-11-01T09:01:00Z")
            add("fulfilment_events",f"placed-{m}-{o}",merchant,order_id=order,from_state=None,to_state="placed",occurred_at=placed)
            add("fulfilment_events",f"processing-{m}-{o}",merchant,order_id=order,from_state="placed",to_state="processing",occurred_at="2026-11-01T09:02:00Z")
            if status in ("shipped","delivered"):
                shipment=add("shipments",f"shipment-{m}-{o}",merchant,order_id=order,status=status,tracking_reference=f"SIM-{m}-{o}",shipped_at="2026-11-02T10:00:00Z",delivered_at="2026-11-04T10:00:00Z" if status=="delivered" else None)
                add("fulfilment_events",f"shipped-{m}-{o}",merchant,order_id=order,from_state="processing",to_state="shipped",occurred_at="2026-11-02T10:00:00Z")
                if status=="delivered":
                    add("fulfilment_events",f"delivered-{m}-{o}",merchant,order_id=order,from_state="shipped",to_state="delivered",occurred_at="2026-11-04T10:00:00Z")
                    add("delivery_events",f"delivery-{m}-{o}",merchant,shipment_id=shipment,event="delivered",occurred_at="2026-11-04T10:00:00Z")
            conversation = add("conversations",f"conversation-{m}-{o}",merchant,customer_id=customers[o],channel="website_chat",created_at="2026-11-05T12:00:00Z")
            case = add("support_cases",f"case-{m}-{o}",merchant,customer_id=customers[o],order_id=order,conversation_id=conversation,reference=f"CASE-{m}-{o}",state="awaiting_human" if o==1 else "open",workflow_checkpoint="refund_approval_pending" if o==1 else "investigate")
            message = add("messages",f"message-{m}-{o}",merchant,conversation_id=conversation,role="customer",reference=f"MSG-{m}-{o}",text=["Please cancel only the headphones; keep the laptop.","My blender arrived damaged. Please help.","Where is my order?"][o],created_at="2026-11-05T12:00:00Z")
            add("case_evidence",f"evidence-{m}-{o}",merchant,case_id=case,source_type="order",source_id=order,verification="fixture_authoritative_record",policy_version_id=version)
            add("agent_findings",f"finding-{m}-{o}",merchant,case_id=case,agent="order_agent",finding="Verified fixture order ownership and state",record_id=order,created_at="2026-11-05T12:01:00Z")
            add("agent_traces",f"trace-{m}-{o}",merchant,case_id=case,agent="orchestrator",tool="orders.read",status="fictional_trace_not_execution",message_id=message,latency_ms=None,tokens=None,cost_usd=None)
            add("agent_actions",f"agent-action-{m}-{o}",merchant,case_id=case,action="investigate_order",status="fictional_record",performed_at="2026-11-05T12:01:00Z")
            if o==1:
                ret=add("return_requests",f"return-{m}",merchant,order_id=order,customer_id=customers[o],case_id=case,status="approved",reason="damaged",policy_version_id=version,approved_by="returns_agent",created_at="2026-11-05T12:02:00Z")
                add("return_items",f"return-item-{m}",merchant,return_request_id=ret,order_item_id=item_ids[0],quantity=1)
                refund=add("refund_requests",f"refund-{m}",merchant,return_request_id=ret,payment_id=payment,amount_cents=total,status="pending_approval")
                add("action_approvals",f"approval-{m}",merchant,refund_request_id=refund,status="pending",required_permission="refund.issue",actor_id=None,expires_at="2026-11-11T12:00:00Z",bound_amount_cents=total)
            add("notifications",f"notification-{m}-{o}",merchant,customer_id=customers[o],case_id=case,type="case_update",created_at="2026-11-05T12:03:00Z")
            add("email_outbox",f"email-{m}-{o}",merchant,customer_id=customers[o],case_id=case,status="simulated_delivered",destination=f"customer-{m}-{o}@example.invalid",provider="simulation")
            add("audit_events",f"audit-{m}-{o}",merchant,case_id=case,action="fixture_case_created",actor_type="fixture_generator",occurred_at="2026-11-05T12:00:00Z")
            add("simulation_events",f"simulation-{m}-{o}",merchant,order_id=order,clock=NOW,seed=SEED,status="preparation_fixture")
    return {"metadata":{"seed":SEED,"clock":NOW,"source_kind":"synthetic","policy_values":"unapproved_fixture_parameters","not_application_execution":True},"tables":tables}


def verify(fixture):
    tables = fixture["tables"]
    by_id = {r["id"]: r for rows in tables.values() for r in rows}
    count = sum(len(rows) for rows in tables.values())
    assert len(by_id)==count, "IDs must be unique"
    target_tables={"merchant_id":"merchants","customer_id":"customers","policy_id":"policies","policy_version_id":"policy_versions","actor_id":"staff","product_id":"products","variant_id":"product_variants","cart_id":"carts","order_id":"orders","shipment_id":"shipments","conversation_id":"conversations","case_id":"support_cases","message_id":"messages","record_id":"orders","source_id":"orders","return_request_id":"return_requests","order_item_id":"order_items","payment_id":"payments","refund_request_id":"refund_requests"}
    ids_by_table={table:{r["id"] for r in rows} for table,rows in tables.items()}
    for rows in tables.values():
        for row in rows:
            for field in target_tables.keys() & row.keys():
                target=row[field]
                if target is not None:
                    assert target in by_id, (field,target)
                    assert target in ids_by_table[target_tables[field]], "wrong foreign-key entity type"
                    assert by_id[target]["merchant_id"]==row["merchant_id"], "cross-merchant reference"
            assert row["source_kind"]=="synthetic"
    for order in tables["orders"]:
        items=[r for r in tables["order_items"] if r["order_id"]==order["id"]]
        payment=next(r for r in tables["payments"] if r["order_id"]==order["id"])
        assert sum(r["purchase_price_cents"]*r["quantity"] for r in items)==payment["amount_cents"]
        assert payment["provider"]=="simulation"
        events=sorted((r for r in tables["fulfilment_events"] if r["order_id"]==order["id"]),key=lambda r:r["occurred_at"])
        state=None
        for event in events:
            assert event["from_state"]==state
            assert (state,event["to_state"]) in {(None,"placed"),("placed","processing"),("processing","shipped"),("shipped","delivered")}
            state=event["to_state"]
        assert state==order["status"]
        case=next(r for r in tables["support_cases"] if r["order_id"]==order["id"])
        assert case["customer_id"]==order["customer_id"]
        assert by_id[case["conversation_id"]]["customer_id"]==order["customer_id"]
        assert all(r["purchase_price_cents"]!=by_id[r["variant_id"]]["catalogue_price_cents"] for r in items), "Purchase prices deliberately differ from current catalogue"
    for ret in tables["return_requests"]:
        assert ret["customer_id"]==by_id[ret["order_id"]]["customer_id"]
        for item in tables["return_items"]:
            if item["return_request_id"]==ret["id"]:
                assert by_id[item["order_item_id"]]["order_id"]==ret["order_id"]
                assert 0 < item["quantity"] <= by_id[item["order_item_id"]]["quantity"]
    for item in tables["order_items"]:
        requested=sum(r["quantity"] for r in tables["return_items"] if r["order_item_id"]==item["id"])
        assert requested <= item["quantity"]-item["cancelled_quantity"], "aggregate returns exceed purchased uncancelled quantity"
    for req in tables["refund_requests"]:
        assert req["status"]=="pending_approval"
        payment=by_id[req["payment_id"]]
        ret=by_id[req["return_request_id"]]
        assert payment["order_id"]==ret["order_id"], "refund payment and return order mismatch"
        order=by_id[ret["order_id"]]
        assert by_id[ret["case_id"]]["customer_id"]==ret["customer_id"]==order["customer_id"]
        # Original preparation format inherits currency from the order. Reject
        # any explicit payment/refund currency that conflicts with that value.
        assert payment.get("currency",order["currency"])==req.get("currency",order["currency"])==order["currency"]
        assert type(req["amount_cents"]) is int and 0 < req["amount_cents"] <= payment["amount_cents"]
        assert payment["status"]=="captured"
        return_value=sum(r["quantity"]*by_id[r["order_item_id"]]["purchase_price_cents"] for r in tables["return_items"] if r["return_request_id"]==ret["id"])
        assert req["amount_cents"] <= return_value, "refund exceeds returned item value"
        assert any(r["refund_request_id"]==req["id"] and r["status"]=="pending" for r in tables["action_approvals"])
    for payment in tables["payments"]:
        assert sum(r["amount_cents"] for r in tables["refund_requests"] if r["payment_id"]==payment["id"]) <= payment["amount_cents"], "aggregate refund requests exceed captured value"
    for approval in tables["action_approvals"]:
        assert approval["bound_amount_cents"]==by_id[approval["refund_request_id"]]["amount_cents"], "approval amount differs from refund"
    assert not tables.get("refund_events"), "No issued refund before approval"
    assert all(r["email"].endswith("@example.invalid") for r in tables["customers"])
    return {"status":"PASS","records":count,"tables":{k:len(v) for k,v in tables.items()},"checks":["unique IDs","all typed foreign references exist","merchant-consistent references","customer-order-case ownership","order/payment totals","ordered fulfilment transition chains","simulated payments only","pending refund approval and no issuance","reserved fictional email domains"],"limits":"Static fixture validation only; no backend, authorization enforcement, model or browser tests performed."}


def main():
    fixture=build()
    raw=(json.dumps(fixture,indent=2,sort_keys=True)+"\n").encode()
    folder=ROOT/"synthetic"
    folder.mkdir(parents=True,exist_ok=True)
    (folder/"retail_seed.json").write_bytes(raw)
    manifest=verify(fixture)
    manifest.update({"seed":SEED,"clock":NOW,"sha256":hashlib.sha256(raw).hexdigest(),"generator":"data/generate_synthetic.py"})
    (ROOT/"manifests").mkdir(parents=True,exist_ok=True)
    (ROOT/"manifests"/"synthetic.json").write_text(json.dumps(manifest,indent=2)+"\n",encoding="utf-8")
    print(json.dumps(manifest,indent=2))


if __name__=="__main__":
    main()
