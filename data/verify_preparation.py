"""Check determinism and verify that representative invalid fixtures are rejected."""
import copy
import hashlib
import json
from pathlib import Path
from generate_synthetic import build, verify


def digest(value):
    return hashlib.sha256((json.dumps(value,indent=2,sort_keys=True)+"\n").encode()).hexdigest()


def main():
    original=build()
    verify(original)
    assert digest(original)==digest(build())
    path=Path(__file__).resolve().parent
    assert digest(original)==hashlib.sha256((path/"synthetic"/"retail_seed.json").read_bytes()).hexdigest()
    mutations={
        "cross_merchant_reference":lambda f:f["tables"]["orders"][0].update(customer_id=f["tables"]["customers"][-1]["id"]),
        "payment_total_mismatch":lambda f:f["tables"]["payments"][0].update(amount_cents=1),
        "invalid_transition":lambda f:f["tables"]["fulfilment_events"][0].update(to_state="delivered"),
        "unapproved_refund_issuance":lambda f:f["tables"]["refund_requests"][0].update(status="issued"),
        "same_merchant_wrong_customer":lambda f:f["tables"]["support_cases"][0].update(customer_id=f["tables"]["customers"][1]["id"]),
        "broken_foreign_key":lambda f:f["tables"]["order_items"][0].update(variant_id="missing"),
        "wrong_same_tenant_foreign_key_type":lambda f:f["tables"]["order_items"][0].update(variant_id=f["tables"]["customers"][0]["id"]),
        "aggregate_return_quantity_exceeded":lambda f:f["tables"]["return_items"].append({**f["tables"]["return_items"][0],"id":"additional-return-item"}),
        "wrong_same_tenant_refund_payment":lambda f:f["tables"]["refund_requests"][0].update(payment_id=f["tables"]["payments"][0]["id"]),
        "refund_exceeds_payment":lambda f:f["tables"]["refund_requests"][0].update(amount_cents=999999),
        "wrong_policy_approval_actor_type":lambda f:f["tables"]["policy_approvals"][0].update(actor_id=f["tables"]["products"][0]["id"]),
        "refund_currency_mismatch":lambda f:f["tables"]["refund_requests"][0].update(currency="EUR"),
    }
    rejected=[]
    for name,mutation in mutations.items():
        fixture=copy.deepcopy(original)
        mutation(fixture)
        try:
            verify(fixture)
        except AssertionError:
            rejected.append(name)
        else:
            raise AssertionError("Invalid fixture accepted: "+name)
    result={"status":"PASS","sha256_run_one":digest(original),"sha256_run_two":digest(build()),"byte_equal_to_saved_fixture":True,"invalid_fixtures_rejected":rejected,"environment":"Python standard library; preparation checks only, no application tests", "date":"2026-11-10"}
    (path/"manifests"/"preparation_checks.json").write_text(json.dumps(result,indent=2)+"\n",encoding="utf-8")
    print(json.dumps(result,indent=2))


if __name__=="__main__":
    main()
