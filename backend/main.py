import json
import os
from contextlib import asynccontextmanager
from pathlib import Path
from typing import Optional

from dotenv import load_dotenv
from fastapi import FastAPI, File, Form, HTTPException, UploadFile
from fastapi.middleware.cors import CORSMiddleware

load_dotenv()

from database import (
    get_audit_by_id,
    init_db,
    list_audits,
    save_audit,
    update_audit_status,
)
from schemas import StatusUpdateRequest
from services.llm_auditor import extract_bill_with_llm, generate_ai_enrichment
from services.pdf_parser import extract_pdf_content
from services.rag_retriever import (
    DEFAULT_POLICY_CLAUSES,
    chunk_policy_text,
    retrieve_clauses_for_flags,
)
from services.rule_engine import run_deterministic_audit

DATA_DIR = Path(__file__).resolve().parent / "data"
with open(DATA_DIR / "sample_cases.json", "r", encoding="utf-8") as f:
    SAMPLE_CASES = json.load(f)


@asynccontextmanager
async def lifespan(app: FastAPI):
    init_db()
    yield


app = FastAPI(title="ClaimShield API", version="1.0.0", lifespan=lifespan)

raw_origins = os.getenv("FRONTEND_URL", "http://localhost:5173")
allowed_origins = [u.strip().rstrip("/") for u in raw_origins.split(",") if u.strip()]
for local_origin in ("http://localhost:5173", "http://127.0.0.1:5173"):
    if local_origin not in allowed_origins:
        allowed_origins.append(local_origin)

app.add_middleware(
    CORSMiddleware,
    allow_origins=allowed_origins,
    allow_origin_regex=r"https://.*\.vercel\.app",
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)


@app.get("/")
def root():
    return {"service": "ClaimShield API", "status": "ok", "docs": "/docs"}


@app.get("/api/health")
def health_check():
    return {"status": "ok", "service": "ClaimShield API"}


@app.get("/api/samples")
def get_samples():
    return [
        {
            "id": case["id"],
            "title": case["title"],
            "hospital_name": case["hospital_name"],
            "billed_total": case["billed_total"],
            "policy": {
                "insurer_name": case["policy"]["insurer_name"],
                "policy_name": case["policy"]["policy_name"],
                "room_rent_cap": case["policy"]["room_rent_cap"],
                "copay_percent": case["policy"]["copay_percent"],
                "has_consumables_rider": case["policy"]["has_consumables_rider"],
            },
        }
        for case in SAMPLE_CASES
    ]


@app.post("/api/audits/analyze")
async def analyze_bill(
    sample_id: Optional[str] = Form(None),
    bill_pdf: Optional[UploadFile] = File(None),
    policy_pdf: Optional[UploadFile] = File(None),
    room_rent_cap: Optional[float] = Form(None),
    copay_percent: Optional[float] = Form(None),
    has_consumables_rider: Optional[bool] = Form(None),
):
    if not sample_id and not bill_pdf:
        raise HTTPException(
            status_code=400, detail="Provide either a sample_id or upload a bill_pdf."
        )

    if sample_id:
        case = next((c for c in SAMPLE_CASES if c["id"] == sample_id), None)
        if not case:
            raise HTTPException(status_code=404, detail="Sample case not found.")
        hospital_name = case["hospital_name"]
        billed_total = float(case["billed_total"])
        line_items = case["line_items"]
        policy = dict(case["policy"])
        clauses = list(policy.get("clauses", DEFAULT_POLICY_CLAUSES))
        source_type = f"sample:{sample_id}"
    else:
        bill_bytes = await bill_pdf.read()
        try:
            pdf_data = extract_pdf_content(bill_bytes)
            extracted = extract_bill_with_llm(pdf_data["raw_text"], pdf_data["tables"])
        except Exception as exc:
            raise HTTPException(status_code=422, detail=f"Bill extraction failed: {exc}")

        hospital_name = extracted.get("hospital_name", "Uploaded Hospital Invoice")
        line_items = extracted.get("line_items", [])
        billed_total = float(extracted.get("billed_total") or sum(i["total_price"] for i in line_items))
        policy = {
            "insurer_name": "Custom Policy",
            "policy_name": policy_pdf.filename if policy_pdf else "Standard Indian Health Policy",
            "room_rent_cap": 5000.0,
            "copay_percent": 0.0,
            "has_consumables_rider": False,
        }
        clauses = DEFAULT_POLICY_CLAUSES
        source_type = f"pdf:{bill_pdf.filename}"

    if room_rent_cap is not None:
        policy["room_rent_cap"] = float(room_rent_cap)
    if copay_percent is not None:
        policy["copay_percent"] = float(copay_percent)
    if has_consumables_rider is not None:
        policy["has_consumables_rider"] = bool(has_consumables_rider)

    if policy_pdf:
        policy_bytes = await policy_pdf.read()
        try:
            policy_parsed = extract_pdf_content(policy_bytes)
            clauses = chunk_policy_text(policy_parsed["raw_text"])
        except Exception as exc:
            raise HTTPException(status_code=422, detail=f"Policy PDF extraction failed: {exc}")

    deterministic = run_deterministic_audit(line_items, billed_total, policy)
    flags_with_clauses = retrieve_clauses_for_flags(clauses, deterministic["flags"])

    ai_enrichment = generate_ai_enrichment(
        hospital_name=hospital_name,
        line_items=line_items,
        summary=deterministic["summary"],
        flags_with_clauses=flags_with_clauses,
    )

    tip_map = {
        e["description"].lower(): e["action_tip"]
        for e in ai_enrichment.get("flag_explanations", [])
    }
    for flag in flags_with_clauses:
        flag["action_tip"] = tip_map.get(
            flag["description"].lower(),
            "Review this charge with the hospital billing desk before final claim submission.",
        )

    audit_record = {
        "hospital_name": hospital_name,
        "source_type": source_type,
        "policy": {k: v for k, v in policy.items() if k != "clauses"},
        "line_items": line_items,
        "summary": deterministic["summary"],
        "room_rent_analysis": deterministic["room_rent_analysis"],
        "flags": flags_with_clauses,
        "rider_covered_items": deterministic["rider_covered_items"],
        "executive_summary": ai_enrichment["executive_summary"],
        "medical_jargon": ai_enrichment["medical_jargon"],
        "dispute_email": ai_enrichment["dispute_email"],
        "ai_model_used": ai_enrichment.get("ai_model_used", "ollama:llama3.2:3b"),
    }

    return save_audit(audit_record)


@app.get("/api/audits")
def get_audits():
    return list_audits()


@app.get("/api/audits/{audit_id}")
def get_single_audit(audit_id: str):
    audit = get_audit_by_id(audit_id)
    if not audit:
        raise HTTPException(status_code=404, detail="Audit record not found.")
    return audit


@app.patch("/api/audits/{audit_id}/status")
def patch_audit_status(audit_id: str, payload: StatusUpdateRequest):
    updated = update_audit_status(audit_id, payload.status)
    if not updated:
        raise HTTPException(status_code=404, detail="Audit record not found.")
    return updated

