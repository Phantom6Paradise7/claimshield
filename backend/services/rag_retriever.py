import re
from rank_bm25 import BM25Okapi

DEFAULT_POLICY_CLAUSES = [
    "Clause 3.1 (Room Rent Limit): If the insured occupies a room exceeding the daily room rent cap, all associated charges including surgeon fees, doctor consultations, and OT charges are reduced proportionately.",
    "Clause 4.2 (IRDAI List I Consumables): Optional consumables such as unsterilized gloves, masks, thermometers, and personal comfort items are non-payable unless a Consumables Cover Rider is active.",
    "Clause 4.5 (IRDAI Lists II, III & IV Overheads): Items subsumed into room, procedure, or treatment costs (admission kits, cotton, gauze, Sterillium, registration fees) cannot be billed separately by the hospital.",
    "Clause 5.1 (Billing Accuracy & Duplicates): Only medically necessary, mathematically verified, non-duplicate itemized charges are admissible for claim settlement.",
]

STOPWORDS = {
    "rs", "inr", "the", "and", "for", "but", "not", "are", "was", "were",
    "with", "from", "into", "this", "that", "have", "has", "per", "day",
}

FLAG_QUERY_HINTS = {
    "MATH_ERROR": "billing accuracy mathematically verified itemized settlement",
    "TOTAL_MISMATCH": "billing accuracy mathematically verified itemized total",
    "DUPLICATE_CHARGE": "duplicate non-duplicate billing accuracy itemized",
    "ROOM_RENT_PROPORTIONATE_DEDUCTION": "room rent limit cap proportionate deduction surgeon doctor ot",
    "IRDAI_LIST_I": "list i optional consumables rider non-payable",
    "IRDAI_LIST_II": "lists ii overheads subsumed room separately",
    "IRDAI_LIST_III": "lists iii overheads subsumed procedure separately",
    "IRDAI_LIST_IV": "lists iv administrative overheads subsumed treatment separately",
}


def _tokenize(text: str) -> list[str]:
    tokens = re.findall(r"[a-z]+", text.lower())
    return [t for t in tokens if len(t) > 1 and t not in STOPWORDS]


def chunk_policy_text(raw_text: str) -> list[str]:
    """Split a policy PDF into clause-level chunks."""
    if not raw_text or not raw_text.strip():
        return DEFAULT_POLICY_CLAUSES

    parts = re.split(r"(?=(?:Clause|Section|Exclusion)\s+\d+[\.\d]*)|\n{2,}", raw_text)
    chunks = [p.strip() for p in parts if p and len(p.strip()) >= 35]

    if not chunks:
        words = raw_text.split()
        chunks = [
            " ".join(words[i : i + 80])
            for i in range(0, len(words), 65)
            if words[i : i + 80]
        ]

    return chunks if chunks else DEFAULT_POLICY_CLAUSES


def retrieve_clauses_for_flags(clauses: list[str], flags: list[dict], top_k: int = 2) -> list[dict]:
    """Attach the top BM25-matched policy clauses to each deterministic flag."""
    corpus = clauses if clauses else DEFAULT_POLICY_CLAUSES
    tokenized_corpus = [_tokenize(c) for c in corpus]
    bm25 = BM25Okapi(tokenized_corpus)

    enriched_flags = []
    for flag in flags:
        hint = FLAG_QUERY_HINTS.get(flag.get("flag_type", ""), "")
        query_text = (
            f"{flag.get('description', '')} {flag.get('flag_type', '')} "
            f"{hint} {flag.get('reason', '')}"
        )
        query_tokens = _tokenize(query_text)
        scores = bm25.get_scores(query_tokens)

        ranked_indices = sorted(
            range(len(corpus)), key=lambda i: scores[i], reverse=True
        )[:top_k]

        matched = [corpus[i] for i in ranked_indices if scores[i] > 0]
        if not matched:
            matched = [corpus[0]]

        flag_copy = dict(flag)
        flag_copy["retrieved_clauses"] = matched
        flag_copy["cited_clause"] = matched[0]
        enriched_flags.append(flag_copy)

    return enriched_flags
