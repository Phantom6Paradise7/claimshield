# ClaimShield — AI Medical Bill & IRDAI Policy Auditor (India)

**Live App:** [https://claimshield.mansabhatt.in](https://claimshield.mansabhatt.in)  
**API Docs (Swagger):** [https://claimshield-tkrb.onrender.com/docs](https://claimshield-tkrb.onrender.com/docs)  
**Developer Portfolio:** [https://www.mansabhatt.in](https://www.mansabhatt.in)  
**YouTube Walkthrough:** [https://youtu.be/58geNUzXX9o](https://youtu.be/58geNUzXX9o)

ClaimShield is a full-stack, AI-assisted hospital bill auditing platform tailored for Indian health insurance policyholders. It audits itemized hospital invoices against **IRDAI Non-Payable Guidelines (Lists I–IV)** and policy sub-limits before claim submission—separating billing errors and hospital-disputable overheads from policy-driven out-of-pocket deductions, citing exact policy clauses via **BM25 RAG**, and generating formal hospital/TPA dispute letters.

---

## 1. Startup Research & Inspiration

| Field | Details |
| :--- | :--- |
| **Reference Startup** | **August AI** ([meetaugust.ai](https://meetaugust.ai)) |
| **Founders & Origin** | Founded in 2022 in Bengaluru by Anuruddh Mishra and Anand Rao |
| **Recent Funding** | **$12M** total funding announced in **November 2026** |
| **Investors** | **Accel**, **Peak XV Partners (Surge)**, and **Claypond Capital** |
| **Target Audience** | Everyday patients and families navigating confusing medical reports, hospital billing, and insurance claims (10M+ users via its free health assistant; newer autonomous bill-dispute agents launching for **US patients first**) |
| **Business Model** | **Freemium B2C** — free AI health chat drives organic acquisition, monetized via **August Care** monthly memberships ($29–$39/month) and pay-per-visit telehealth ($39/visit) bundling physician access, lab discounts, and insurance navigation |

### Problem Statement
Being hospitalized leaves patients and families with a second exhausting burden: decoding opaque hospital invoices, spotting inflated or duplicate charges, and fighting unexpected insurance claim deductions. While August AI's November 2026 bill-dispute agents focus on **US healthcare billing workflows** first, Indian health insurance operates under completely different regulatory rules—specifically **IRDAI Lists I–IV non-payable classifications**, **consumables rider exceptions**, and **proportionate room-rent deductions** (where exceeding a daily room cap reduces surgeon, doctor, and OT payouts by the same percentage).

### How ClaimShield Differentiates
* **Deterministic Indian Insurance Math (Zero LLM Hallucinations):** All rupee arithmetic, duplicate detection, IRDAI Lists I–IV classification, co-payment math, and proportionate room-rent cuts run in a deterministic Python rule engine rather than delegating financial calculations to an LLM.
* **Actionability Separation:** Explicitly separates **Disputable with Hospital** charges (math errors, duplicate diagnostics, IRDAI Lists II–IV bundled overheads) from **Policy Exclusions** (IRDAI List I consumables, room-cap cuts, co-pay).
* **What-If Policy Simulator:** Lets users adjust daily room-rent caps, co-payment percentages, and Consumables Cover Riders in real time to visualize how policy structure impacts out-of-pocket exposure.
* **Clause-Grounded BM25 Policy RAG:** Retrieves and cites the exact policy clause behind every flagged line item.
* **Hybrid Privacy-First AI Architecture:** Supports **100% local offline inference via Ollama** (`llama3.2:3b`) and fast **cloud inference via Groq** (`openai/gpt-oss-20b`) with automatic provider switching and a deterministic fallback.

---

## 2. System Architecture

```text
Hospital Invoice (PDF Upload or 1-Click Sample Bill)
        │
        ▼
[1] Ingestion Layer (pdfplumber + LLM normalization for custom PDFs)
        │
        ▼
[2] Deterministic Rule Engine (rule_engine.py)
    ├── Line-item math & duplicate diagnostic detection
    ├── IRDAI Lists I–IV regex classification (whole-word matching)
    └── Indian proportionate room-rent deduction & co-pay calculation
        │
        ▼
[3] Policy Clause RAG Retriever (rank-bm25)
    └── Matches each flag to its exact policy / IRDAI clause citation
        │
        ▼
[4] Structured AI Enrichment (Groq openai/gpt-oss-20b / Local Ollama + Pydantic v2)
    └── Executive summary, plain-English jargon decoder, action tips & dispute email
        │
        ▼
[5] Persistence & UI (MongoDB Atlas + FastAPI + React/Vite What-If Dashboard)
```

---

## 3. Open-Source Ecosystem Research

| Tool / Library | Role in ClaimShield | Why Chosen |
| :--- | :--- | :--- |
| **FastAPI & Pydantic v2** | REST API & strict JSON schema validation | Automatic OpenAPI docs (`/docs`) and strict type validation on LLM outputs to prevent malformed UI states. |
| **pdfplumber** | Hospital PDF text & table extraction | Accurately extracts structured tabular rows from multi-column medical invoices without paid OCR APIs. |
| **rank-bm25** | Policy Clause RAG retrieval | Lightweight, zero-latency lexical retrieval ideal for exact insurance terminology (`Clause 4.5`, `IRDAI List II`, `Room Rent Cap`) without heavy vector-embedding overhead. |
| **Ollama (`llama3.2:3b`)** | Local offline LLM provider | Enables private, zero-cost medical document auditing directly on a local machine. |
| **Groq (`openai/gpt-oss-20b`)** | Cloud production LLM provider | Sub-second (~0.8–1.0s) structured JSON inference on free-tier cloud hosting (Render). |
| **React + Vite** | Interactive frontend dashboard | Fast builds and instant client-side reactivity for the What-If Policy Simulator. |
| **MongoDB Atlas (`pymongo`)** | Persistent audit history store | Stores completed audits and tracks dispute workflow states (`Draft`, `Disputed`, `Resolved`) across sessions. |

---

## 4. Key Engineering Challenges Solved

1. **Preventing False-Positive IRDAI Substring Matches:** Early keyword checks matched `"ppe"` inside `"Laparoscopic Appendectomy"`, misclassifying a surgical fee as an IRDAI List I consumable. Switched `rule_engine.py` to compiled whole-word regex boundaries (`\b...\b`).
2. **Eliminating Currency Noise in BM25 Retrieval:** Tokens like `"Rs."` and numeric amounts skewed BM25 clause scores toward unrelated clauses. Added query sanitization before tokenization to ensure exact clause retrieval.
3. **Strict Schema Alignment Across Local & Cloud LLMs:** Made `cited_clause` optional inside `AuditEnrichmentSchema` (`schemas.py`) so Groq focuses strictly on actionable patient guidance while deterministic BM25 RAG remains the sole source of truth for policy clause citations.

---

## 5. Local Development Setup

### Prerequisites
* Python 3.10+
* Node.js 18+
* MongoDB Atlas URI *(optional — automatically falls back to an in-memory store if omitted)*
* Groq API key **or** local Ollama (`ollama pull llama3.2:3b`)

### Backend Setup
```bash
cd backend
python -m venv venv
# Windows: .\venv\Scripts\Activate.ps1  |  macOS/Linux: source venv/bin/activate
pip install -r requirements.txt
```

Create `backend/.env`:
```env
MONGO_URI=your_mongodb_atlas_uri
LLM_PROVIDER=auto
GROQ_API_KEY=your_groq_api_key
GROQ_MODEL=openai/gpt-oss-20b
OLLAMA_HOST=http://localhost:11434
OLLAMA_MODEL=llama3.2:3b
FRONTEND_URL=http://localhost:5173
```

Run FastAPI:
```bash
uvicorn main:app --reload
```

### Frontend Setup
```bash
cd frontend
npm install
npm run dev
```

Create `frontend/.env` (optional for local development; defaults to `http://localhost:8000`):
```env
VITE_API_URL=http://localhost:8000
```

---

---

## 6. Future Scope & Improvements

* **Scanned & Handwritten Invoice OCR:** Integrate layout-aware OCR (e.g., PaddleOCR / Tesseract) to audit camera-captured or stamped hospital bills beyond digital PDFs.
* **Custom User Policy Ingestion:** Allow policyholders to upload their own insurer policy PDFs to dynamically build per-user BM25/hybrid RAG indexes.
* **Multilingual Support:** Deliver plain-English and regional Indian language summaries and dispute drafts (Hindi, Tamil, Bengali, Marathi) for broader accessibility.
* **ABDM / TPA Integration:** Connect with India's Ayushman Bharat Digital Mission (ABHA) records and TPA portals for automated pre-claim checks and dispute tracking.


## 7. Deployment Stack

* **Frontend:** Vercel (`frontend/` root directory) mapped to **`https://claimshield.mansabhatt.in`**
* **Backend:** Render Web Service (`backend/` root directory) at `https://claimshield-tkrb.onrender.com`
* **Database:** MongoDB Atlas M0 Cluster
* **License:** MIT