"""Investigation brief generation.

The brief explains a case; it never scores one. Input is a structured evidence
package assembled from the database (case scores, evidence items with source
IDs, timeline, network context). Two generators produce the same section
structure:

- LLM generator (optional): used when LLM_API_KEY is set. The model is told to
  use only the supplied evidence, cite evidence IDs, and never claim fraud is
  proven. Its output is validated (all sections present, no prohibited
  language); anything that fails validation falls back to the template.
- Template generator (always available): deterministic text built directly from
  the evidence package.
"""
from __future__ import annotations

import json
import logging
import re

import requests

from app.core.config import settings
from app.models import tables as T

log = logging.getLogger("claimshield.brief")

SECTIONS = ["investigation_summary", "observed_evidence", "timeline", "network_context", "financial_impact",
            "risk_interpretation", "recommended_human_action", "limitations"]
SECTION_TITLES = {"investigation_summary": "Investigation Summary", "observed_evidence": "Observed Evidence",
                  "timeline": "Timeline", "network_context": "Network Context", "financial_impact": "Financial Impact",
                  "risk_interpretation": "Risk Interpretation", "recommended_human_action": "Recommended Human Action",
                  "limitations": "Limitations"}

STANDARD_LIMITATIONS = [
    "All data is synthetic; findings illustrate the method and do not describe real people or organisations.",
    "Risk scores indicate elevated FWA risk that requires human review; they are not a determination of fraud.",
    "Rules, anomaly models and graph analytics can produce false positives and false negatives.",
    "Missing or incomplete records (e.g. referrals, delivery confirmations) can create or hide signals.",
    "Historical investigation outcomes may reflect past enforcement patterns and bias.",
    "Final decisions belong to authorised investigators after records review.",
]
PROHIBITED = re.compile(r"\b(fraud (is|was|has been) (proven|confirmed|established)|committed fraud|is fraudulent|"
                        r"guilty|criminal(ly)? liable|definitively fraud)\b", re.I)

SYSTEM_PROMPT = """You are an SIU investigation assistant for a healthcare payer.

Use ONLY the supplied evidence package. Do not invent facts, numbers, dates, people or records.
Do not claim fraud is proven; use language such as "elevated FWA risk", "pattern consistent with", "requires review".
Cite evidence items by their id in square brackets, e.g. [CASE-P0102-E01], and claims/referrals by their IDs.
Clearly separate: observed evidence, risk interpretation, network context, financial/member impact,
recommended human action, and limitations. Keep a neutral, factual, professional tone.

Return ONLY a JSON object with exactly these keys, each a list of short paragraphs or bullet strings:
investigation_summary, observed_evidence, timeline, network_context, financial_impact,
risk_interpretation, recommended_human_action, limitations"""


def evidence_package(case: T.Case, evidence: list[T.Evidence], timeline: list[T.CaseTimeline],
                     network: T.Network | None) -> dict:
    return {
        "case": {"case_id": case.case_id, "entity_type": case.entity_type, "entity_id": case.entity_id,
                 "entity_name": case.entity_name, "risk_score": case.risk_score,
                 "components": {"rules": case.rule_risk, "ml_anomaly": case.ml_risk, "graph": case.graph_risk,
                                "historical": case.historical_risk},
                 "future_risk": {"30_day": case.future_risk_30, "60_day": case.future_risk_60,
                                 "90_day": case.future_risk_90},
                 "potential_exposure_usd": round(case.potential_exposure, 2), "member_impact": case.member_impact,
                 "severity": case.severity, "evidence_strength": case.evidence_strength,
                 "confidence": case.confidence, "system_recommendation": case.recommendation,
                 "recommendation_reason": case.recommendation_reason, "categories": case.categories,
                 "provider_ids": case.provider_ids, "status": case.status},
        "evidence": [{"id": e.evidence_id, "method": e.method, "title": e.title, "description": e.description,
                      "source_table": e.source_table, "source_ids_sample": (e.source_ids or [])[:6],
                      "source_count": len(e.source_ids or []), "source_fields": e.source_fields,
                      "strength": round(e.strength, 2), "severity": e.severity} for e in evidence],
        "timeline": [{"date": str(t.event_date), "type": t.event_type, "description": t.description,
                      "source_id": t.source_id} for t in timeline],
        "network": None if network is None else {"network_id": network.network_id,
                                                 "risk_score": network.risk_score, "summary": network.summary,
                                                 "providers": network.provider_ids, "facilities": network.facility_ids,
                                                 "signals": network.signals},
        "standard_limitations": STANDARD_LIMITATIONS,
    }


# ------------------------------------------------------------- template brief
def template_brief(pkg: dict) -> dict:
    c = pkg["case"]
    ev = pkg["evidence"]
    rules = [e for e in ev if e["method"] == "RULE" and "(weak signal)" not in e["title"]]
    weak = [e for e in ev if "(weak signal)" in e["title"]]
    comps = c["components"]
    fut = c["future_risk"]
    summary = [
        f"{c['entity_name']} ({c['entity_type'].lower()} {c['entity_id']}) shows elevated FWA risk "
        f"(risk score {c['risk_score']:.0f}/100, severity {c['severity']}) based on {len(rules)} rule-based "
        f"signal(s) and {len(ev)} evidence item(s) in total.",
        f"Evidence strength is {c['evidence_strength']}; the system recommendation is "
        f"\"{c['system_recommendation']}\". This brief summarises observed data for human review and is not "
        f"a finding of fraud.",
    ]
    observed = [f"[{e['id']}] {e['title']} ({e['method']}, strength {e['strength']:.2f}): {e['description']} "
                f"Sources: {e['source_table']} ({e['source_count']} record(s)"
                + (f", e.g. {', '.join(e['source_ids_sample'][:3])}" if e["source_ids_sample"] else "") + ")."
                for e in ev if e["method"] != "PREDICTION"]
    if weak:
        observed.append(f"{len(weak)} additional weak (sub-threshold) signal(s) are shown for context only.")
    tl = [f"{t['date']} - {t['description']}" + (f" ({t['source_id']})" if t["source_id"] else "")
          for t in pkg["timeline"]]
    net = pkg["network"]
    graph_ev = [e for e in ev if e["method"] == "GRAPH"]
    if net:
        network = [f"Graph analytics place this entity in candidate network {net['network_id']} "
                   f"(network risk {net['risk_score']:.0f}/100): {net['summary']}",
                   f"Providers: {', '.join(net['providers'])}; facilities: {', '.join(net['facilities']) or 'none'}."]
    elif graph_ev:
        network = [f"[{graph_ev[0]['id']}] {graph_ev[0]['description']}"]
    else:
        network = ["No material network ties were identified; signals appear specific to this entity."]
    financial = [
        f"Estimated potential exposure: ${c['potential_exposure_usd']:,.0f}. This counts each flagged claim once, "
        "using the portion of the billed amount plausibly at risk under the triggering rule (e.g. the full "
        "amount for a duplicate, the amount above panel rates for unbundling).",
        f"Member impact: {c['member_impact']} distinct member(s) appear on flagged claims.",
    ]
    interp = [
        f"Final risk {c['risk_score']:.0f}/100 combines rules {comps['rules']:.0f}, ML anomaly "
        f"{comps['ml_anomaly']:.0f}, graph {comps['graph']:.0f} and historical {comps['historical']:.0f} "
        "(weights 40/25/20/15, floored at 80% of the rule score).",
        f"Predicted repeat/escalation risk: 30-day {fut['30_day']:.0f}, 60-day {fut['60_day']:.0f}, "
        f"90-day {fut['90_day']:.0f}. This forecasts continued flagged activity; it is not a probability of fraud.",
        f"Confidence / evidence strength: {c['evidence_strength']}. {c['recommendation_reason']}",
    ]
    rec = c["system_recommendation"]
    actions = [f"System recommendation: {rec}. A human investigator must confirm before any action."]
    if rec.startswith("PRIORITIZE"):
        actions += ["Assign to an SIU investigator and request medical records for a sample of the cited claims.",
                    "Verify referral documentation and ownership disclosures for the linked entities.",
                    "Consider targeted pre-payment review while the investigation is open."]
    elif rec.startswith("REQUEST"):
        actions += ["Request supporting records (orders, notes, delivery confirmations) for the cited claims.",
                    "Re-assess after records review; escalate only if the records do not support the services."]
    else:
        actions += ["Do not escalate on current evidence. Monitor future claims and request additional evidence.",
                    "Re-review automatically if new independent signals appear."]
    limits = list(pkg["standard_limitations"])
    if c["evidence_strength"] == "LOW":
        limits.insert(0, "Evidence strength is LOW: the case rests on a single or weak signal and may be benign.")
    return {"sections": {"investigation_summary": summary, "observed_evidence": observed, "timeline": tl,
                         "network_context": network, "financial_impact": financial, "risk_interpretation": interp,
                         "recommended_human_action": actions, "limitations": limits},
            "generator": "template", "notice": None}


# ------------------------------------------------------------------ LLM brief
def _call_llm(pkg: dict) -> str:
    user = "Evidence package (JSON):\n" + json.dumps(pkg, default=str)
    if settings.llm_provider == "anthropic":
        r = requests.post("https://api.anthropic.com/v1/messages", timeout=settings.llm_timeout_s, headers={
            "x-api-key": settings.llm_api_key, "anthropic-version": "2023-06-01", "content-type": "application/json"},
            json={"model": settings.llm_model, "max_tokens": 2500, "system": SYSTEM_PROMPT,
                  "messages": [{"role": "user", "content": user}]})
        r.raise_for_status()
        return "".join(b.get("text", "") for b in r.json().get("content", []))
    # OpenAI-compatible chat completions endpoint
    import os
    base = os.getenv("LLM_BASE_URL", "https://api.openai.com/v1").rstrip("/")
    r = requests.post(f"{base}/chat/completions", timeout=settings.llm_timeout_s,
                      headers={"Authorization": f"Bearer {settings.llm_api_key}"},
                      json={"model": settings.llm_model, "messages": [
                          {"role": "system", "content": SYSTEM_PROMPT}, {"role": "user", "content": user}]})
    r.raise_for_status()
    return r.json()["choices"][0]["message"]["content"]


def validate_llm_output(text: str) -> dict:
    m = re.search(r"\{.*\}", text, re.S)
    if not m:
        raise ValueError("LLM response was not JSON")
    data = json.loads(m.group(0))
    missing = [s for s in SECTIONS if s not in data]
    if missing:
        raise ValueError(f"LLM response missing sections: {missing}")
    out = {}
    for s in SECTIONS:
        v = data[s]
        v = [v] if isinstance(v, str) else [str(x) for x in v]
        joined = " ".join(v)
        if PROHIBITED.search(joined):
            raise ValueError("LLM response used prohibited determinative language")
        out[s] = v
    return out


def generate_brief(pkg: dict) -> dict:
    if not settings.llm_api_key:
        b = template_brief(pkg)
        b["notice"] = "No LLM API key configured - deterministic template brief generated from the same evidence."
        return b
    try:
        sections = validate_llm_output(_call_llm(pkg))
        # Standard limitations are always present, whatever the model wrote
        for lim in STANDARD_LIMITATIONS:
            if lim not in sections["limitations"]:
                sections["limitations"].append(lim)
        return {"sections": sections, "generator": f"llm:{settings.llm_model}",
                "notice": "AI-generated narrative constrained to the structured evidence package. Verify against "
                          "the cited sources."}
    except Exception as exc:
        log.warning("LLM brief failed, using template fallback: %s", exc)
        b = template_brief(pkg)
        b["notice"] = f"LLM unavailable or output rejected ({type(exc).__name__}); deterministic template used."
        return b


def render_markdown(case_id: str, brief: dict) -> str:
    lines = [f"# Investigation Brief - {case_id}", ""]
    for s in SECTIONS:
        lines += [f"## {SECTION_TITLES[s]}", ""] + [f"- {x}" for x in brief["sections"][s]] + [""]
    return "\n".join(lines)
