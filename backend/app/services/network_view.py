"""Builds interactive network views (nodes + edges + per-node detail) from the entity graph.

Every node and edge comes from the loaded data; risk values come from the latest
analysis. Views are capped so they stay readable in the browser.
"""
from __future__ import annotations

import pandas as pd
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models import tables as T
from app.services.analysis import AnalysisState
from ml.pipeline import _jsonable


def _provider_scores(db: Session, pids) -> dict[str, T.ProviderScore]:
    return {s.provider_id: s for s in db.scalars(select(T.ProviderScore).where(T.ProviderScore.provider_id.in_(pids)))}


def build_view(db: Session, provider_ids: list[str], focus: str | None = None, max_members: int = 18,
               max_claims: int = 10, neighbor_limit: int = 6) -> dict:
    ctx, g = AnalysisState.ensure_graph()
    if g is None:
        return {"nodes": [], "edges": [], "warning": "No data loaded."}
    core = [p for p in provider_ids if f"Provider:{p}" in g]
    if not core:
        return {"nodes": [], "edges": [], "warning": "Provider(s) not found in the loaded data."}
    nodes: dict[str, dict] = {}
    edges: dict[tuple, dict] = {}

    def add_node(n: str, role: str = "context"):
        if n not in nodes:
            d = g.nodes[n]
            nodes[n] = {"id": n, "type": d.get("type"), "entity_id": d.get("id"), "label": d.get("label"),
                        "role": role, "attrs": {k: v for k, v in d.items() if k not in ("type", "id", "label")}}
        elif role == "core":
            nodes[n]["role"] = "core"

    def add_edge(a: str, b: str, etype: str, **attrs):
        key = (a, b, etype) if etype == "REFERRED_TO" else (min(a, b), max(a, b), etype)
        if key not in edges:
            edges[key] = {"id": f"{a}->{b}:{etype}", "source": a, "target": b, "type": etype, **attrs}

    core_nodes = [f"Provider:{p}" for p in core]
    for n in core_nodes:
        add_node(n, "core")
    # Referral neighbours (strongest flows), facilities, ownership, locations, investigations
    for n in core_nodes:
        refs = [(m, d) for m, d in g[n].items() if d.get("type") == "REFERRED_TO"]
        refs.sort(key=lambda x: -x[1].get("weight", 0))
        for m, d in refs[:neighbor_limit]:
            if d.get("weight", 0) < 3 and m not in core_nodes:
                continue
            add_node(m, "core" if m in core_nodes else "neighbor")
            src = f"Provider:{d.get('source')}"
            dst = m if src == n else n
            add_edge(src, dst, "REFERRED_TO", weight=d.get("weight", 0))
        for m, d in g[n].items():
            t = d.get("type")
            if t in ("WORKS_AT", "OWNS", "INVESTIGATED"):
                add_node(m)
                add_edge(n, m, t)
    # Facilities -> location and ownership
    for n in [x for x in list(nodes) if x.startswith("Facility:")]:
        for m, d in g[n].items():
            if d.get("type") == "LOCATED_AT":
                add_node(m)
                add_edge(n, m, "LOCATED_AT")
            elif d.get("type") == "OWNS":
                if m.startswith("Provider:") and m not in nodes:
                    add_node(m, "neighbor")
                elif m.startswith("OwnershipGroup:"):
                    add_node(m)
                add_edge(m, n, "OWNS")
    # Members: those treated by several core providers first, then by flagged-claim volume
    flags = pd.DataFrame([(f.claim_id, f.provider_id, f.rule, f.amount_at_risk) for f in db.scalars(
        select(T.ClaimFlag).where(T.ClaimFlag.provider_id.in_(core)))],
        columns=["claim_id", "provider_id", "rule", "amount_at_risk"])
    claims = ctx.claims[ctx.claims.provider_id.isin(core)]
    if len(claims):
        flagged_ids = set(flags.claim_id) - set(flags[flags.rule == "excessive_utilization"].claim_id)
        mstats = claims.assign(flagged=claims.claim_id.isin(flagged_ids)).groupby("member_id").agg(
            providers=("provider_id", "nunique"), flagged=("flagged", "sum"), n=("claim_id", "size"))
        mstats = mstats.sort_values(["providers", "flagged", "n"], ascending=False).head(max_members)
        for mid, r in mstats.iterrows():
            mn = f"Member:{mid}"
            if mn not in g:
                continue
            add_node(mn)
            nodes[mn]["attrs"].update({"claims_with_core": int(r.n), "flagged_claims": int(r.flagged),
                                       "core_providers": int(r.providers)})
            for p in claims[claims.member_id == mid].provider_id.unique():
                d = g.get_edge_data(f"Provider:{p}", mn) or {}
                add_edge(f"Provider:{p}", mn, "TREATED", claims=d.get("claims", 0),
                         amount=round(d.get("amount", 0.0), 2))
        # Claim nodes: the highest-exposure flagged claims (SUBMITTED by provider, for member)
        if len(flags):
            top = flags[~flags.rule.isin(["excessive_utilization"])].sort_values(
                "amount_at_risk", ascending=False).drop_duplicates("claim_id").head(max_claims)
            cl = claims.set_index("claim_id")
            for r in top.itertuples():
                if r.claim_id not in cl.index:
                    continue
                c = cl.loc[r.claim_id]
                cn = f"Claim:{r.claim_id}"
                nodes[cn] = {"id": cn, "type": "Claim", "entity_id": r.claim_id, "label": r.claim_id, "role": "evidence",
                             "attrs": {"procedure_code": c.procedure_code, "amount": round(float(c.claim_amount), 2),
                                       "service_date": str(c.service_date.date()), "rule": r.rule,
                                       "member_id": c.member_id, "status": c.status}}
                add_edge(f"Provider:{r.provider_id}", cn, "SUBMITTED")
                mn = f"Member:{c.member_id}"
                if mn in g:
                    add_node(mn)
                    add_edge(cn, mn, "FOR_MEMBER")
    # Attach risk + details
    pids = [n.split(":", 1)[1] for n in nodes if n.startswith("Provider:")]
    scores = _provider_scores(db, pids)
    for n, v in nodes.items():
        if v["type"] == "Provider":
            s = scores.get(v["entity_id"])
            v["risk"] = round(s.final_risk, 1) if s else None
            pc = ctx.claims[ctx.claims.provider_id == v["entity_id"]]
            v["details"] = {"specialty": v["attrs"].get("specialty"), "location": v["attrs"].get("location"),
                            "claims": int(len(pc)), "billed": round(float(pc.claim_amount.sum()), 2),
                            "sample_claims": pc.nlargest(5, "claim_amount").claim_id.tolist(),
                            "triggered_rules": s.triggered_rules if s else [],
                            "evidence_strength": s.evidence_strength if s else None,
                            "network_id": s.network_id if s else None}
        elif v["type"] == "Member":
            mc = ctx.claims[ctx.claims.member_id == v["entity_id"]]
            fl = v["attrs"].get("flagged_claims", 0)
            v["risk"] = round(min(100.0, 100 * fl / max(len(mc), 1)), 1)
            v["details"] = {"claims": int(len(mc)), "providers": int(mc.provider_id.nunique()),
                            "sample_claims": mc.claim_id.head(5).tolist(), "location": v["attrs"].get("location")}
        elif v["type"] == "Facility":
            fc = ctx.claims[ctx.claims.facility_id == v["entity_id"]]
            v["risk"] = None
            v["details"] = {"claims": int(len(fc)), "billed": round(float(fc.claim_amount.sum()), 2),
                            "providers_billing": int(fc.provider_id.nunique()),
                            "facility_type": v["attrs"].get("facility_type"),
                            "sample_claims": fc.nlargest(5, "claim_amount").claim_id.tolist()}
        elif v["type"] == "Claim":
            v["risk"] = None
            v["details"] = v["attrs"]
        else:
            v["risk"] = None
            v["details"] = v["attrs"]
        v["relationships"] = [{"type": e["type"], "other": e["target"] if e["source"] == n else e["source"],
                               "direction": "out" if e["source"] == n else "in",
                               **({"weight": e["weight"]} if "weight" in e else {})}
                              for e in edges.values() if n in (e["source"], e["target"])]
    return _jsonable({"nodes": list(nodes.values()), "edges": list(edges.values()), "focus": focus,
                      "counts": pd.Series([v["type"] for v in nodes.values()]).value_counts().to_dict()})
