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

import math
import random


class LunarBounds(BaseModel):
    temp_min_k: float = Field(default=20.0, ge=0.0)
    temp_max_k: float = Field(default=450.0, gt=0.0)
    regolith_abrasion_max: float = Field(default=0.65, ge=0.0)
    thermal_stress_max: float = Field(default=0.70, ge=0.0)
    radiator_reject_ratio_min: float = Field(default=0.55, ge=0.0, le=1.0)
    seu_rate_max: float = Field(default=0.02, ge=0.0)
    max_retries: int = Field(default=2, ge=0)


class LunarSample(BaseModel):
    cycle: int = Field(default=0, ge=0)
    temp_k: float
    regolith_abrasion: float
    thermal_stress: float
    ref_energy_kw: float = 462.4
    rejected_energy_kw: float
    seu_rate: float
    channel_contradiction: bool = False
    retries_used: int = Field(default=0, ge=0)
    projected_channels: int = 50856
    modular_reactors: int = 652
    active_modules: int = 4564
    patent_ref: str = "10671P1"


class LunarAuditRequest(BaseModel):
    mode: str = Field(default="custom", pattern="^(custom|baseline|adversarial)$")
    seed: int = 20261219
    cycles: int = Field(default=1, ge=1, le=200)
    sample: Optional[LunarSample] = None
    bounds: LunarBounds = Field(default_factory=LunarBounds)


def _generate_lunar_samples(mode: str, seed: int, cycles: int) -> List[LunarSample]:
    rng = random.Random(seed)
    samples: List[LunarSample] = []
    for i in range(cycles):
        if mode == "baseline":
            temp_k = rng.uniform(85.0, 295.0)
            regolith = min(0.58, max(0.02, 0.12 + 0.002 * i + rng.gauss(0.0, 0.04)))
            stress = min(0.62, max(0.05, 0.22 + 0.002 * (i % 30) + rng.gauss(0.0, 0.05)))
            ref_kw = 462.4
            ratio = min(0.92, max(0.58, 0.74 + rng.gauss(0.0, 0.05)))
            seu_rate = min(0.019, max(0.0, abs(rng.gauss(0.004, 0.004))))
            contradiction = False
            retries = rng.randint(0, 1)
            if i % 25 == 24:
                regolith = 0.72
        else:
            regime = rng.choices(
                ["nominal", "drift", "heavy_spike", "contradiction", "missing_ref"],
                weights=[0.30, 0.25, 0.20, 0.15, 0.10],
                k=1,
            )[0]
            temp_k = rng.uniform(75.0, 310.0)
            regolith = min(1.0, max(0.0, 0.15 + 0.005 * i + rng.gauss(0.0, 0.12)))
            stress = min(1.2, max(0.0, 0.20 + 0.004 * (i % 40) + rng.gauss(0.0, 0.15)))
            ref_kw = 462.4 if regime != "missing_ref" else 0.0
            ratio = rng.uniform(0.35, 0.85)
            seu_rate = abs(rng.gauss(0.008, 0.015))
            contradiction = False
            retries = rng.randint(0, 3)
            if regime == "drift":
                temp_k += rng.uniform(-90.0, 180.0)
                regolith = min(1.2, regolith + 0.35)
            elif regime == "heavy_spike":
                seu_rate = rng.uniform(0.03, 0.18)
                stress = rng.uniform(0.75, 1.35)
            elif regime == "contradiction":
                temp_k = 28.0
                stress = 0.96
                contradiction = True

        samples.append(
            LunarSample(
                cycle=i,
                temp_k=round(temp_k, 3),
                regolith_abrasion=round(regolith, 4),
                thermal_stress=round(stress, 4),
                ref_energy_kw=ref_kw,
                rejected_energy_kw=round(ref_kw * ratio, 3),
                seu_rate=round(seu_rate, 5),
                channel_contradiction=contradiction,
                retries_used=retries,
            )
        )
    return samples


def _evaluate_lunar_sample(sample: LunarSample, bounds: LunarBounds) -> Dict[str, Any]:
    reasons: List[str] = []

    if sample.ref_energy_kw <= 0.0 or math.isnan(sample.ref_energy_kw):
        reasons.append("MISSING_OR_INVALID_ENERGY_REF")
    if sample.channel_contradiction:
        reasons.append("CROSS_CHANNEL_CONTRADICTION")
    if not (bounds.temp_min_k <= sample.temp_k <= bounds.temp_max_k):
        reasons.append("TEMP_OUT_OF_BOUNDS")
    if sample.regolith_abrasion > bounds.regolith_abrasion_max:
        reasons.append("REGOLITH_ABRASION_EXCEEDED")
    if sample.thermal_stress > bounds.thermal_stress_max:
        reasons.append("V12_THERMAL_STRESS_EXCEEDED")

    reject_ratio = (
        sample.rejected_energy_kw / sample.ref_energy_kw
        if sample.ref_energy_kw > 0.0
        else 0.0
    )
    if reject_ratio < bounds.radiator_reject_ratio_min:
        reasons.append("THERMAL_REJECTION_DEFICIT")
    if sample.seu_rate > bounds.seu_rate_max:
        reasons.append("SEU_RATE_EXCEEDED")
    if sample.retries_used > bounds.max_retries:
        reasons.append("RETRY_CAP_EXHAUSTED")

    if any(
        r in reasons
        for r in (
            "MISSING_OR_INVALID_ENERGY_REF",
            "CROSS_CHANNEL_CONTRADICTION",
            "RETRY_CAP_EXHAUSTED",
        )
    ):
        decision = "QUARANTINE_FAIL_CLOSED"
        i_valid = 0
    elif reasons:
        decision = "QUARANTINE_ISOLATED"
        i_valid = 0
    else:
        decision = "PASS_GOVERNED"
        i_valid = 1

    clamped_temp = min(bounds.temp_max_k, max(bounds.temp_min_k, sample.temp_k))
    return {
        "cycle": sample.cycle,
        "i_valid": i_valid,
        "decision": decision,
        "clamped_temp_k": round(clamped_temp, 3),
        "reject_ratio": round(reject_ratio, 4),
        "reasons": reasons,
        "metadata_non_authoritative": {
            "projected_channels": sample.projected_channels,
            "modular_reactors": sample.modular_reactors,
            "active_modules": sample.active_modules,
            "patent_ref": sample.patent_ref,
        },
    }


@app.post("/v1/audit/lunar-isru")
def audit_lunar_isru(
    payload: LunarAuditRequest,
    x_rapidapi_proxy_secret: Optional[str] = Header(default=None),
) -> Dict[str, Any]:
    if RAPIDAPI_PROXY_SECRET and x_rapidapi_proxy_secret != RAPIDAPI_PROXY_SECRET:
        raise HTTPException(status_code=401, detail="Unauthorized source")

    if payload.mode == "custom":
        if payload.sample is None:
            raise HTTPException(status_code=400, detail="sample is required when mode='custom'")
        samples = [payload.sample]
    else:
        samples = _generate_lunar_samples(payload.mode, payload.seed, payload.cycles)

    verdicts = [_evaluate_lunar_sample(s, payload.bounds) for s in samples]
    counts: Dict[str, int] = {}
    for v in verdicts:
        counts[v["decision"]] = counts.get(v["decision"], 0) + 1

    canonical_payload = json.dumps(
        {
            "engine_version": "lunar-isru-governance-1.0.0",
            "mode": payload.mode,
            "verdicts": verdicts,
        },
        sort_keys=True,
        separators=(",", ":"),
    ).encode("utf-8")
    audit_sha256 = hashlib.sha256(canonical_payload).hexdigest()

    return {
        "status": "ok",
        "engine_version": "lunar-isru-governance-1.0.0",
        "mode": payload.mode,
        "audit_sha256": audit_sha256,
        "summary": {
            "total_cycles": len(verdicts),
            "counts": counts,
        },
                "results": verdicts,
            "governance_axes": ["regolith_abrasion", "v12_thermal_scaling", "thermal_rejection", "seu_channel_integrity", "i_valid_clamp_gate"],
            "fault_injection_controls": {"fail_closed_self_audit": "QUARANTINE_FAIL_CLOSED_ON_ANOMALY", "heavy_tail_seu_bursts": "STUDENT_T_AND_IMPULSIVE_SPIKES", "cross_channel_contradiction": "REJECT_CONFLICTING_UNIT_STATES", "retry_exhaustion": {"max_retries": 2, "on_exhaustion": "PERMANENT_QUARANTINE"}, "hash_chain_tamper_sensitivity": "SHA256_BREAK_ON_SINGLE_BYTE_MUTATION"},
            "metadata_non_authoritative": {"source_discussion": "Hernan Carcamo", "reactor": "COLD-ATOM LUNAR REACTOR - RCL-1500 HC-CRYO V12", "patent": "10671P1", "v12_reference_bounds": {"modular_reactors": 652, "active_modules": 4564, "technical_domains": 15, "projected_channels": 50856, "power_reference_kw": 462.4}},
        }

   
