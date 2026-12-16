import json
import re
from pathlib import Path

DATA_DIR = Path(__file__).resolve().parent.parent / "data"
with open(DATA_DIR / "irdai_non_payables.json", "r", encoding="utf-8") as f:
    IRDAI_RULES = json.load(f)


def check_math_errors(line_items: list[dict], billed_total: float) -> list[dict]:
    """Flag row-level multiplication errors and grand-total mismatches."""
    flags = []
    computed_sum = 0.0

    for idx, item in enumerate(line_items):
        qty = float(item.get("quantity", 1))
        unit_price = float(item.get("unit_price", 0))
        total_price = float(item.get("total_price", 0))
        expected = round(qty * unit_price, 2)
        computed_sum += total_price

        if abs(expected - total_price) > 0.01:
            overcharge = round(total_price - expected, 2)
            flags.append({
                "item_index": idx,
                "description": item["description"],
                "flag_type": "MATH_ERROR",
                "severity": "HIGH",
                "disputable_with_hospital": overcharge > 0,
                "amount": abs(overcharge),
                "reason": (
                    f"Billed Rs. {total_price:,.2f} for {qty:g} x Rs. {unit_price:,.2f}, "
                    f"but expected Rs. {expected:,.2f} (difference: Rs. {overcharge:,.2f})."
                ),
            })

    computed_sum = round(computed_sum, 2)
    if abs(computed_sum - round(billed_total, 2)) > 0.01:
        diff = round(billed_total - computed_sum, 2)
        flags.append({
            "item_index": None,
            "description": "Grand Total Mismatch",
            "flag_type": "TOTAL_MISMATCH",
            "severity": "HIGH",
            "disputable_with_hospital": diff > 0,
            "amount": abs(diff),
            "reason": (
                f"Sum of itemized rows is Rs. {computed_sum:,.2f}, "
                f"but invoice grand total is Rs. {billed_total:,.2f}."
            ),
        })

    return flags


def detect_duplicates(line_items: list[dict]) -> list[dict]:
    """Flag identical items billed more than once on the same date for the same price."""
    seen = {}
    flags = []

    for idx, item in enumerate(line_items):
        key = (
            str(item.get("date", "")).strip(),
            item.get("description", "").strip().lower(),
            round(float(item.get("total_price", 0)), 2),
        )
        if key in seen:
            flags.append({
                "item_index": idx,
                "description": item["description"],
                "flag_type": "DUPLICATE_CHARGE",
                "severity": "HIGH",
                "disputable_with_hospital": True,
                "amount": round(float(item.get("total_price", 0)), 2),
                "reason": (
                    f"Duplicate entry matching row #{seen[key] + 1} on {key[0]} "
                    f"for Rs. {key[2]:,.2f}."
                ),
            })
        else:
            seen[key] = idx

    return flags


def match_irdai_rules(line_items: list[dict], has_consumables_rider: bool) -> dict:
    """Match line items against IRDAI Lists I-IV."""
    flags = []
    rider_covered_items = []

    for idx, item in enumerate(line_items):
        desc_lower = item.get("description", "").lower()
        amount = round(float(item.get("total_price", 0)), 2)

        for rule in IRDAI_RULES:
            terms = [rule["keyword"].lower()] + [a.lower() for a in rule.get("aliases", [])]
            if any(re.search(rf"\b{re.escape(term)}s?\b", desc_lower) for term in terms):
                if rule["irdai_list"] == "List I" and rule["covered_by_consumables_rider"] and has_consumables_rider:
                    rider_covered_items.append({
                        "item_index": idx,
                        "description": item["description"],
                        "amount": amount,
                        "irdai_list": rule["irdai_list"],
                        "note": "Covered because Consumables Rider is enabled.",
                    })
                else:
                    is_disputable = bool(rule["disputable_with_hospital"])
                    flags.append({
                        "item_index": idx,
                        "description": item["description"],
                        "flag_type": f"IRDAI_{rule['irdai_list'].upper().replace(' ', '_')}",
                        "irdai_list": rule["irdai_list"],
                        "severity": "HIGH" if is_disputable else "MEDIUM",
                        "disputable_with_hospital": is_disputable,
                        "covered_by_consumables_rider": rule["covered_by_consumables_rider"],
                        "amount": amount,
                        "reason": rule["reason"],
                    })
                break

    return {"flags": flags, "rider_covered": rider_covered_items}


def calculate_room_rent_deduction(line_items: list[dict], room_rent_cap: float) -> dict:
    """Calculate direct room excess plus Indian proportionate deduction on associated fees."""
    if not room_rent_cap or room_rent_cap <= 0:
        return {
            "breached": False,
            "room_excess": 0.0,
            "proportionate_ratio": 0.0,
            "proportionate_cut": 0.0,
            "total_room_rent_impact": 0.0,
            "flag": None,
        }

    room_items = [item for item in line_items if item.get("category", "").lower() == "room"]
    if not room_items:
        return {
            "breached": False,
            "room_excess": 0.0,
            "proportionate_ratio": 0.0,
            "proportionate_cut": 0.0,
            "total_room_rent_impact": 0.0,
            "flag": None,
        }

    highest_room = max(room_items, key=lambda x: float(x.get("unit_price", 0)))
    billed_rate = float(highest_room.get("unit_price", 0))
    days = float(highest_room.get("quantity", 1))

    if billed_rate <= room_rent_cap:
        return {
            "breached": False,
            "room_excess": 0.0,
            "proportionate_ratio": 0.0,
            "proportionate_cut": 0.0,
            "total_room_rent_impact": 0.0,
            "flag": None,
        }

    ratio = 1.0 - (room_rent_cap / billed_rate)
    room_excess = round((billed_rate - room_rent_cap) * days, 2)

    associated_categories = {"surgeon", "doctor", "ot", "procedure"}
    eligible_associated_sum = sum(
        float(item.get("total_price", 0))
        for item in line_items
        if item.get("category", "").lower() in associated_categories
    )
    proportionate_cut = round(eligible_associated_sum * ratio, 2)
    total_impact = round(room_excess + proportionate_cut, 2)

    flag = {
        "item_index": None,
        "description": highest_room["description"],
        "flag_type": "ROOM_RENT_PROPORTIONATE_DEDUCTION",
        "severity": "HIGH",
        "disputable_with_hospital": False,
        "amount": total_impact,
        "reason": (
            f"Room billed at Rs. {billed_rate:,.0f}/day exceeds policy cap of Rs. {room_rent_cap:,.0f}/day "
            f"(excess: Rs. {room_excess:,.2f}). Triggers a {ratio * 100:.1f}% proportionate cut "
            f"(Rs. {proportionate_cut:,.2f}) across Rs. {eligible_associated_sum:,.2f} in surgeon, doctor, and OT fees."
        ),
    }

    return {
        "breached": True,
        "billed_room_rate": billed_rate,
        "policy_room_cap": room_rent_cap,
        "room_excess": room_excess,
        "proportionate_ratio": round(ratio, 4),
        "proportionate_cut": proportionate_cut,
        "total_room_rent_impact": total_impact,
        "flag": flag,
    }


def run_deterministic_audit(line_items: list[dict], billed_total: float, policy: dict) -> dict:
    """Orchestrate all deterministic checks and compute rupee totals + baseline score."""
    has_rider = bool(policy.get("has_consumables_rider", False))
    room_cap = float(policy.get("room_rent_cap", 0))
    copay_pct = float(policy.get("copay_percent", 0))

    math_flags = check_math_errors(line_items, billed_total)
    dup_flags = detect_duplicates(line_items)
    irdai_result = match_irdai_rules(line_items, has_rider)
    room_result = calculate_room_rent_deduction(line_items, room_cap)

    all_flags = math_flags + dup_flags + irdai_result["flags"]
    if room_result["flag"]:
        all_flags.append(room_result["flag"])

    disputable_total = round(
        sum(f["amount"] for f in all_flags if f.get("disputable_with_hospital")), 2
    )
    non_payable_oop = round(
        sum(
            f["amount"]
            for f in irdai_result["flags"]
            if not f.get("disputable_with_hospital")
        ),
        2,
    )
    room_impact = room_result["total_room_rent_impact"]

    admissible_before_copay = max(
        0.0, round(billed_total - disputable_total - non_payable_oop - room_impact, 2)
    )
    copay_amount = round(admissible_before_copay * (copay_pct / 100.0), 2)
    estimated_insurer_payout = round(admissible_before_copay - copay_amount, 2)
    estimated_out_of_pocket = round(non_payable_oop + room_impact + copay_amount, 2)

    score = 100
    score -= len(math_flags) * 15
    score -= len(dup_flags) * 15
    score -= sum(8 for f in irdai_result["flags"] if f["disputable_with_hospital"])
    score -= sum(4 for f in irdai_result["flags"] if not f["disputable_with_hospital"])
    if room_result["breached"]:
        score -= 20
    readiness_score = max(10, min(100, score))

    return {
        "summary": {
            "billed_total": round(billed_total, 2),
            "disputable_with_hospital": disputable_total,
            "non_payable_consumables": non_payable_oop,
            "room_rent_impact": room_impact,
            "copay_amount": copay_amount,
            "estimated_out_of_pocket": estimated_out_of_pocket,
            "estimated_insurer_payout": estimated_insurer_payout,
            "readiness_score": readiness_score,
        },
        "room_rent_analysis": {k: v for k, v in room_result.items() if k != "flag"},
        "flags": all_flags,
        "rider_covered_items": irdai_result["rider_covered"],
    }


if __name__ == "__main__":
    with open(DATA_DIR / "sample_cases.json", "r", encoding="utf-8") as f:
        cases = json.load(f)

    for case in cases:
        print(f"\n================ {case['title']} ================")
        result = run_deterministic_audit(
            case["line_items"], case["billed_total"], case["policy"]
        )
        print(json.dumps(result["summary"], indent=2))
        print(f"Flags found: {len(result['flags'])}")
        for flag in result["flags"]:
            print(f"  - [{flag['flag_type']}] {flag['description']}: Rs. {flag['amount']} | {flag['reason']}")

