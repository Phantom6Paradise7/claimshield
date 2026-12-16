import json
import os
import time
import httpx
from ollama import Client
from schemas import AuditEnrichmentSchema, ExtractedBillSchema

LLM_PROVIDER = os.getenv("LLM_PROVIDER", "auto").strip().lower()
OLLAMA_HOST = os.getenv("OLLAMA_HOST", "http://localhost:11434")
OLLAMA_MODEL = os.getenv("OLLAMA_MODEL", "llama3.2:3b")
OLLAMA_TIMEOUT = float(os.getenv("OLLAMA_TIMEOUT", "45"))

GROQ_API_KEY = os.getenv("GROQ_API_KEY", "").strip()
GROQ_MODEL = os.getenv("GROQ_MODEL", "openai/gpt-oss-20b")
GROQ_URL = "https://api.groq.com/openai/v1/chat/completions"

DEFAULT_JARGON = [
    {
        "term": "Proportionate Deduction",
        "plain_english": "If your hospital room exceeds your policy's daily room-rent cap, insurers reduce surgeon, doctor, and OT fees by the same percentage.",
    },
    {
        "term": "IRDAI Lists II-IV Overheads",
        "plain_english": "Hospital items like admission kits, gauze, cotton, and registration fees that must be bundled into room or treatment charges rather than billed separately.",
    },
    {
        "term": "IRDAI List I Consumables",
        "plain_english": "Disposable items like gloves, masks, and PPE kits that are non-payable under standard plans unless you hold a Consumables Cover Rider.",
    },
]


def _use_groq() -> bool:
    if LLM_PROVIDER == "groq":
        return bool(GROQ_API_KEY)
    if LLM_PROVIDER == "ollama":
        return False
    return bool(GROQ_API_KEY)


def _get_ollama_client() -> Client:
    return Client(host=OLLAMA_HOST, timeout=OLLAMA_TIMEOUT)


def _call_groq_json(prompt: str, max_tokens: int = 2048) -> str:
    headers = {
        "Authorization": f"Bearer {GROQ_API_KEY}",
        "Content-Type": "application/json",
    }
    payload = {
        "model": GROQ_MODEL,
        "messages": [
            {
                "role": "system",
                "content": "You are a precise Indian medical billing auditor. Always respond with valid JSON only.",
            },
            {"role": "user", "content": prompt},
        ],
        "response_format": {"type": "json_object"},
        "temperature": 0.1,
        "max_tokens": max_tokens,
    }
    with httpx.Client(timeout=30.0) as client:
        resp = client.post(GROQ_URL, headers=headers, json=payload)
        resp.raise_for_status()
        return resp.json()["choices"][0]["message"]["content"]


def extract_bill_with_llm(raw_text: str, tables: list[dict]) -> dict:
    """Pass 1: Convert raw PDF text/tables into normalized JSON line items."""
    prompt = f"""
Extract the hospital name, grand total (INR), and every billed line item from this Indian hospital invoice.
Map each item category strictly to one of:
room, surgeon, doctor, ot, procedure, diagnostics, pharmacy, consumables, admin, other.
Preserve exact billed numbers - do NOT fix arithmetic errors in the bill.

Return ONLY valid JSON with this exact structure:
{{
  "hospital_name": "string",
  "billed_total": 0.0,
  "line_items": [
    {{
      "date": "YYYY-MM-DD",
      "description": "string",
      "category": "room",
      "quantity": 1.0,
      "unit_price": 0.0,
      "total_price": 0.0
    }}
  ]
}}

EXTRACTED TABLES:
{json.dumps(tables[:6], ensure_ascii=False)}

RAW TEXT:
{raw_text[:6000]}
""".strip()

    t0 = time.perf_counter()
    if _use_groq():
        print(f"[ClaimShield LLM] Extracting PDF via Groq ({GROQ_MODEL})...", flush=True)
        raw_json = _call_groq_json(prompt, max_tokens=2500)
    else:
        print(f"[ClaimShield LLM] Extracting PDF via Ollama ({OLLAMA_MODEL})...", flush=True)
        client = _get_ollama_client()
        response = client.chat(
            model=OLLAMA_MODEL,
            messages=[{"role": "user", "content": prompt}],
            format=ExtractedBillSchema.model_json_schema(),
            options={
                "temperature": 0.1,
                "num_ctx": 3072,
                "num_predict": 900,
                "repeat_penalty": 1.15,
            },
        )
        raw_json = response.message.content

    print(f"[ClaimShield LLM] PDF extraction finished in {time.perf_counter() - t0:.1f}s", flush=True)
    parsed = ExtractedBillSchema.model_validate_json(raw_json)
    return parsed.model_dump()


def _fallback_enrichment(hospital_name: str, summary: dict, flags: list[dict]) -> dict:
    """Deterministic fallback used if LLM provider times out or is unreachable."""
    disputable = [f for f in flags if f.get("disputable_with_hospital")]
    bullet_lines = "\n".join(
        f"- {f['description']} (Rs. {f['amount']:,.2f}): {f['reason']}"
        for f in disputable
    ) or "- Requesting itemized verification of all non-payable deductions."

    email = (
        f"Subject: Request for Itemized Bill Review & Revision - {hospital_name}\n\n"
        f"Dear Billing Department / TPA Desk,\n\n"
        f"I am writing regarding the hospitalization invoice totaling Rs. {summary['billed_total']:,.2f}. "
        f"Upon reviewing the bill against IRDAI Non-Payable Guidelines (Lists I-IV) and my health insurance policy, "
        f"the following charges totaling Rs. {summary['disputable_with_hospital']:,.2f} appear to be billing errors, "
        f"duplicates, or overheads subsumed into room/procedure charges:\n\n"
        f"{bullet_lines}\n\n"
        f"Kindly revise the final invoice by removing these charges prior to TPA claim submission.\n\n"
        f"Regards,\n[Patient / Policyholder Name]\n[Policy Number / UHID]"
    )

    return {
        "executive_summary": (
            f"Audited Rs. {summary['billed_total']:,.2f} billed by {hospital_name}. "
            f"You can dispute Rs. {summary['disputable_with_hospital']:,.2f} directly with the hospital, "
            f"while policy sub-limits and non-payables leave an estimated Rs. {summary['estimated_out_of_pocket']:,.2f} out-of-pocket."
        ),
        "medical_jargon": DEFAULT_JARGON,
        "flag_explanations": [
            {
                "description": f["description"],
                "action_tip": (
                    "Ask the hospital billing desk to remove this line item before final settlement."
                    if f.get("disputable_with_hospital")
                    else "Verify whether your policy includes a rider or higher sub-limit for this expense."
                ),
            }
            for f in flags
        ],
        "dispute_email": email,
        "ai_model_used": "deterministic-fallback",
    }


def generate_ai_enrichment(
    hospital_name: str,
    line_items: list[dict],
    summary: dict,
    flags_with_clauses: list[dict],
) -> dict:
    """Pass 2: Generate concise explanations, jargon glossary, and dispute email."""
    compact_flags = [
        {
            "description": f["description"],
            "flag_type": f["flag_type"],
            "amount": f["amount"],
            "disputable_with_hospital": f.get("disputable_with_hospital", False),
        }
        for f in flags_with_clauses
    ]

    prompt = f"""
You are ClaimShield, an Indian medical bill auditor speaking to the PATIENT.
Use ONLY these exact verified facts - do not swap or invent rupee amounts:
- Hospital: {hospital_name}
- Total Billed: Rs. {summary['billed_total']:,.0f}
- Amount the PATIENT can dispute and remove from the hospital bill: Rs. {summary['disputable_with_hospital']:,.0f}
- Patient estimated out-of-pocket cost (policy room cap / non-payables / co-pay): Rs. {summary['estimated_out_of_pocket']:,.0f}
- Estimated insurer payout: Rs. {summary['estimated_insurer_payout']:,.0f}
- Flags: {json.dumps(compact_flags)}

Return ONLY valid JSON with this exact structure:
{{
  "executive_summary": "2 short sentences telling the patient they can dispute Rs. {summary['disputable_with_hospital']:,.0f} with the hospital and face Rs. {summary['estimated_out_of_pocket']:,.0f} in out-of-pocket policy deductions.",
  "medical_jargon": [
    {{"term": "string", "plain_english": "1 simple sentence"}}
  ],
  "flag_explanations": [
    {{"description": "exact flag description", "action_tip": "concise 12-word tip for the patient"}}
  ],
  "dispute_email": "Polite, firm email under 130 words addressed to hospital billing desk requesting removal of disputable items totaling Rs. {summary['disputable_with_hospital']:,.0f}, using [Patient Name] and [Policy Number]."
}}
Provide exactly 3 items in medical_jargon and one entry per flag in flag_explanations.
""".strip()

    t0 = time.perf_counter()
    try:
        if _use_groq():
            print(f"[ClaimShield LLM] Starting Groq enrichment ({GROQ_MODEL})...", flush=True)
            raw_json = _call_groq_json(prompt, max_tokens=2048)
            model_tag = f"groq:{GROQ_MODEL}"
        else:
            print(f"[ClaimShield LLM] Starting Ollama enrichment ({OLLAMA_MODEL})...", flush=True)
            client = _get_ollama_client()
            response = client.chat(
                model=OLLAMA_MODEL,
                messages=[{"role": "user", "content": prompt}],
                format=AuditEnrichmentSchema.model_json_schema(),
                options={
                    "temperature": 0.1,
                    "num_ctx": 2048,
                    "num_predict": 700,
                    "repeat_penalty": 1.15,
                },
            )
            raw_json = response.message.content
            model_tag = f"ollama:{OLLAMA_MODEL}"

        result = AuditEnrichmentSchema.model_validate_json(raw_json).model_dump()

        existing_terms = {j["term"].strip().lower() for j in result.get("medical_jargon", [])}
        jargon = list(result.get("medical_jargon", []))
        for item in DEFAULT_JARGON:
            if len(jargon) >= 3:
                break
            if item["term"].lower() not in existing_terms:
                jargon.append(item)
        result["medical_jargon"] = jargon
        result["ai_model_used"] = model_tag

        print(f"[ClaimShield LLM] Enrichment ({model_tag}) finished in {time.perf_counter() - t0:.1f}s", flush=True)
        return result
    except Exception as exc:
        print(
            f"[ClaimShield LLM] LLM call failed after {time.perf_counter() - t0:.1f}s ({exc}) - using fallback.",
            flush=True,
        )
        return _fallback_enrichment(hospital_name, summary, flags_with_clauses)




