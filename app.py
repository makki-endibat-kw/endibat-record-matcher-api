import hashlib
import json
import os
import re
from typing import Any, Dict, List, Optional
from fastapi import FastAPI, Header, HTTPException
from pydantic import BaseModel, Field

app = FastAPI(title="Deterministic Record Matcher API", version="1.0.0")

RAPIDAPI_PROXY_SECRET = os.getenv("RAPIDAPI_PROXY_SECRET", "")


class RecordItem(BaseModel):
    id: str
    name: str
    email: Optional[str] = None
    domain: Optional[str] = None
    country: Optional[str] = None
    extra: Dict[str, Any] = Field(default_factory=dict)


class MatchOptions(BaseModel):
    match_threshold: float = Field(default=0.85, ge=0.0, le=1.0)
    review_threshold: float = Field(default=0.65, ge=0.0, le=1.0)
    max_candidates: int = Field(default=3, ge=1, le=10)


class MatchRequest(BaseModel):
    source_records: List[RecordItem]
    target_records: List[RecordItem]
    options: MatchOptions = Field(default_factory=MatchOptions)


def normalize_text(value: Optional[str]) -> str:
    if not value:
        return ""
    cleaned = value.lower().strip()
    cleaned = re.sub(r"[^a-z0-9\s]", " ", cleaned)
    tokens = [
        t for t in cleaned.split()
        if t not in {"ltd", "limited", "inc", "corp", "corporation", "co", "llc", "plc", "gmbh", "the"}
    ]
    return " ".join(tokens)


def token_jaccard_score(a: str, b: str) -> float:
    set_a = set(a.split())
    set_b = set(b.split())
    if not set_a or not set_b:
        return 0.0
    return len(set_a & set_b) / len(set_a | set_b)


def extract_domain(record: RecordItem) -> str:
    if record.domain:
        return record.domain.lower().strip().removeprefix("www.")
    if record.email and "@" in record.email:
        return record.email.split("@", 1)[1].lower().strip().removeprefix("www.")
    return ""


def compute_pair_score(src: RecordItem, tgt: RecordItem) -> Dict[str, Any]:
    norm_src = normalize_text(src.name)
    norm_tgt = normalize_text(tgt.name)
    name_score = token_jaccard_score(norm_src, norm_tgt)

    src_dom = extract_domain(src)
    tgt_dom = extract_domain(tgt)
    domain_exact = bool(src_dom and tgt_dom and src_dom == tgt_dom)

    country_aligned = bool(
        src.country and tgt.country and
        src.country.strip().lower()[:2] == tgt.country.strip().lower()[:2]
    )

    score = (0.65 * name_score) + (0.25 * (1.0 if domain_exact else 0.0)) + (0.10 * (1.0 if country_aligned else 0.0))
    score = round(min(score, 1.0), 4)

    anomalies = []
    if src_dom and tgt_dom and not domain_exact:
        anomalies.append("DOMAIN_MISMATCH")
    if src.country and tgt.country and not country_aligned:
        anomalies.append("COUNTRY_MISMATCH")

    return {
        "target_id": tgt.id,
        "confidence": score,
        "signals": {
            "name_similarity": round(name_score, 4),
            "domain_exact": domain_exact,
            "country_aligned": country_aligned,
        },
        "anomalies": anomalies,
    }


@app.get("/health")
def health() -> Dict[str, str]:
    return {"status": "healthy"}


@app.post("/v1/match-records")
def match_records(
    payload: MatchRequest,
    x_rapidapi_proxy_secret: Optional[str] = Header(default=None),
) -> Dict[str, Any]:
    if RAPIDAPI_PROXY_SECRET and x_rapidapi_proxy_secret != RAPIDAPI_PROXY_SECRET:
        raise HTTPException(status_code=401, detail="Unauthorized source")

    results = []
    matched_count = 0
    review_count = 0
    unmatched_count = 0

    for src in payload.source_records:
        scored = [compute_pair_score(src, tgt) for tgt in payload.target_records]
        scored.sort(key=lambda item: item["confidence"], reverse=True)
        top_candidates = scored[: payload.options.max_candidates]
        best = top_candidates[0] if top_candidates else None

        best_conf = best["confidence"] if best else 0.0
        if best and best_conf >= payload.options.match_threshold:
            decision = "MATCH"
            matched_count += 1
        elif best and best_conf >= payload.options.review_threshold:
            decision = "REVIEW"
            review_count += 1
        else:
            decision = "NO_MATCH"
            unmatched_count += 1

        results.append({
            "source_id": src.id,
            "decision": decision,
            "confidence": best_conf,
            "best_match_id": best["target_id"] if best else None,
            "signals": best["signals"] if best else {},
            "anomalies": best["anomalies"] if best else [],
            "candidates": top_candidates,
        })

    canonical_payload = json.dumps(
        {
            "engine_version": "deterministic-matcher-1.0.0",
            "results": results,
        },
        sort_keys=True,
        separators=(",", ":"),
    ).encode("utf-8")
    audit_sha256 = hashlib.sha256(canonical_payload).hexdigest()

    return {
        "status": "ok",
        "engine_version": "deterministic-matcher-1.0.0",
        "audit_sha256": audit_sha256,
        "summary": {
            "total_source": len(payload.source_records),
            "matched": matched_count,
            "review": review_count,
            "unmatched": unmatched_count,
        },
        "results": results,
    }
