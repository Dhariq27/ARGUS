"""Graph / network analytics with NetworkX.

Two graphs are built:

1. The *entity graph* (for exploration and visualisation): Provider, Member,
   Facility, Location, OwnershipGroup and Investigation nodes, joined by
   TREATED/SUBMITTED, REFERRED_TO, WORKS_AT, OWNS, LOCATED_AT and INVESTIGATED
   edges. Claim nodes are added on demand for case sub-graphs (32K claim nodes
   would make the global graph unreadable without adding analytic value).

2. The *strong-tie provider graph* (for detection): providers linked only by
   material ties - concentrated referral flows, ownership links that carry
   referrals, or heavily shared member panels. Connected groups in this graph
   are candidate coordinated networks, scored by how suspicious their members
   are and how tightly they are bound together.
"""
from __future__ import annotations

from dataclasses import dataclass, field

import networkx as nx
import numpy as np
import pandas as pd

from ml.features.context import AnalysisContext
from ml.rules.engine import RuleResults


@dataclass
class GraphConfig:
    referral_min_count: int = 8
    referral_min_out_share: float = 0.30
    referral_min_in_share: float = 0.50
    shared_members_min: int = 20
    shared_members_min_jaccard: float = 0.25
    suspicious_rule_risk: float = 40.0
    max_community_size: int = 8


@dataclass
class GraphResults:
    entity_graph: nx.Graph
    tie_graph: nx.Graph
    provider_features: pd.DataFrame     # index provider_id
    networks: list[dict] = field(default_factory=list)
    graph_risk: pd.Series = field(default_factory=pd.Series)
    provider_network: dict[str, str] = field(default_factory=dict)


def nid(kind: str, ident: str) -> str:
    return f"{kind}:{ident}"


def build_entity_graph(ctx: AnalysisContext) -> nx.Graph:
    g = nx.Graph()
    for r in ctx.providers.itertuples():
        g.add_node(nid("Provider", r.provider_id), type="Provider", id=r.provider_id, label=r.name,
                   specialty=r.specialty, location=r.location)
        if pd.notna(r.facility_id):
            g.add_edge(nid("Provider", r.provider_id), nid("Facility", r.facility_id), type="WORKS_AT")
        if pd.notna(r.location):
            g.add_edge(nid("Provider", r.provider_id), nid("Location", r.location), type="LOCATED_AT")
    for r in ctx.facilities.itertuples():
        g.add_node(nid("Facility", r.facility_id), type="Facility", id=r.facility_id, label=r.name,
                   facility_type=r.facility_type, location=r.location)
        if pd.notna(r.location):
            g.add_edge(nid("Facility", r.facility_id), nid("Location", r.location), type="LOCATED_AT")
    loc_name = dict(zip(ctx.locations.location_id, ctx.locations.name)) if len(ctx.locations) else {}
    for n in [n for n in g.nodes if n.startswith("Location:")]:
        lid = n.split(":", 1)[1]
        g.nodes[n].update(type="Location", id=lid, label=loc_name.get(lid, lid))
    for r in ctx.relationships[ctx.relationships.relationship_type == "OWNS"].itertuples():
        kind = {"PROVIDER": "Provider", "OWNERSHIP_GROUP": "OwnershipGroup", "FACILITY": "Facility"}.get(
            str(r.source_type), "Entity")
        src = nid(kind, r.source_id)
        if kind == "OwnershipGroup":
            g.add_node(src, type="OwnershipGroup", id=r.source_id, label=f"Ownership group {r.source_id}")
        g.add_edge(src, nid("Facility", r.target_id), type="OWNS")
    # Provider-provider referral flows
    if len(ctx.referrals):
        flows = ctx.referrals.groupby(["referring_provider_id", "receiving_provider_id"]).size()
        for (a, b), k in flows.items():
            g.add_edge(nid("Provider", a), nid("Provider", b), type="REFERRED_TO", weight=int(k), source=a)
    # Provider-member treatment edges (aggregated claims)
    agg = ctx.active_claims.groupby(["provider_id", "member_id"]).agg(n=("claim_id", "size"),
                                                                     amt=("claim_amount", "sum"))
    for (p, m), r in agg.iterrows():
        g.add_edge(nid("Provider", p), nid("Member", m), type="TREATED", claims=int(r.n), amount=float(r.amt))
    for r in ctx.members.itertuples():
        mnode = nid("Member", r.member_id)
        if mnode in g:
            g.nodes[mnode].update(type="Member", id=r.member_id, label=r.member_id, location=r.location)
    for r in ctx.investigations.dropna(subset=["provider_id"]).itertuples():
        inode = nid("Investigation", r.investigation_id)
        g.add_node(inode, type="Investigation", id=r.investigation_id, label=f"{r.investigation_id} ({r.outcome})",
                   outcome=r.outcome, opened=str(r.opened_date.date()) if pd.notna(r.opened_date) else None)
        g.add_edge(nid("Provider", r.provider_id), inode, type="INVESTIGATED")
    for n, d in g.nodes(data=True):
        if "type" not in d:
            kind, ident = n.split(":", 1)
            d.update(type=kind, id=ident, label=ident)
    return g


def _member_sets(ctx: AnalysisContext) -> dict[str, set]:
    return ctx.active_claims.groupby("provider_id").member_id.apply(set).to_dict()


def build_tie_graph(ctx: AnalysisContext, rules: RuleResults, cfg: GraphConfig) -> nx.Graph:
    h = nx.Graph()
    h.add_nodes_from(ctx.providers.provider_id)
    r = ctx.referrals
    if len(r):
        pair = r.groupby(["referring_provider_id", "receiving_provider_id"]).size()
        out_tot = r.groupby("referring_provider_id").size()
        in_tot = r.groupby("receiving_provider_id").size()
        for (a, b), k in pair.items():
            if k < cfg.referral_min_count:
                continue
            out_s, in_s = k / out_tot[a], k / in_tot[b]
            if out_s >= cfg.referral_min_out_share or in_s >= cfg.referral_min_in_share:
                h.add_edge(a, b, referral=int(k), out_share=round(float(out_s), 3), in_share=round(float(in_s), 3))
    # Ownership ties that carry referral flow (from the shared-ownership rule)
    for hit in rules.hits:
        if hit.rule == "shared_ownership" and hit.triggered:
            other = hit.metrics.get("counterparty")
            if other:
                h.add_edge(hit.provider_id, other, ownership=True)
    # Direct ownership: provider owns the facility where another provider works
    owns = ctx.relationships[(ctx.relationships.relationship_type == "OWNS")
                             & (ctx.relationships.source_type == "PROVIDER")]
    fac_staff = ctx.providers.groupby("facility_id").provider_id.apply(list).to_dict()
    flow: dict[frozenset, int] = {}
    if len(r):
        for (a, b), k in r.groupby(["referring_provider_id", "receiving_provider_id"]).size().items():
            flow[frozenset((a, b))] = flow.get(frozenset((a, b)), 0) + int(k)
    for o in owns.itertuples():
        for p in fac_staff.get(o.target_id, []):
            # Owning a clinic where colleagues work is normal; it only becomes a tie when the owner
            # and the staff provider also exchange referrals.
            if p != o.source_id and flow.get(frozenset((o.source_id, p)), 0) >= 3:
                h.add_edge(o.source_id, p, ownership=True, owned_facility=o.target_id)
    # Heavily shared member panels
    ms = _member_sets(ctx)
    pids = [p for p, s in ms.items() if len(s) >= cfg.shared_members_min]
    member_to_p: dict[str, list[str]] = {}
    for p in pids:
        for m in ms[p]:
            member_to_p.setdefault(m, []).append(p)
    counts: dict[tuple[str, str], int] = {}
    for plist in member_to_p.values():
        if len(plist) > 25:   # very common members (e.g. frequent ER users) carry little signal
            continue
        for i in range(len(plist)):
            for j in range(i + 1, len(plist)):
                key = (plist[i], plist[j]) if plist[i] < plist[j] else (plist[j], plist[i])
                counts[key] = counts.get(key, 0) + 1
    for (a, b), k in counts.items():
        if k < cfg.shared_members_min:
            continue
        jac = k / len(ms[a] | ms[b])
        if jac >= cfg.shared_members_min_jaccard:
            h.add_edge(a, b, shared_members=int(k), jaccard=round(float(jac), 3))
    return h


def _communities(h: nx.Graph, cfg: GraphConfig) -> list[set[str]]:
    out = []
    for comp in nx.connected_components(h):
        if len(comp) < 2:
            continue
        if len(comp) <= cfg.max_community_size:
            out.append(set(comp))
        else:  # split large components (Louvain) so networks stay investigable
            sub = h.subgraph(comp)
            for c in nx.community.louvain_communities(sub, seed=7):
                if len(c) >= 2:
                    out.append(set(c))
    return out


def analyze_graph(ctx: AnalysisContext, rules: RuleResults, cfg: GraphConfig | None = None) -> GraphResults:
    cfg = cfg or GraphConfig()
    eg = build_entity_graph(ctx)
    h = build_tie_graph(ctx, rules, cfg)
    rr = rules.rule_risk
    susp = set(rr[rr >= cfg.suspicious_rule_risk].index)
    inv_providers = set(ctx.investigations.provider_id.dropna())
    ms = _member_sets(ctx)
    claims = ctx.active_claims

    # ---- candidate networks
    networks = []
    provider_network: dict[str, str] = {}
    for comm in _communities(h, cfg):
        sub = h.subgraph(comm)
        provs = sorted(comm)
        risks = sorted((float(rr.get(p, 0)) for p in provs), reverse=True)
        member_risk = float(np.mean(risks[:3]))
        frac_susp = sum(p in susp for p in provs) / len(provs)
        e = list(sub.edges(data=True))
        has_own = any(d.get("ownership") for *_, d in e)
        conc = max([max(d.get("out_share", 0), d.get("in_share", 0)) for *_, d in e] + [0])
        jac = max([d.get("jaccard", 0) for *_, d in e] + [0])
        has_inv = any(p in inv_providers for p in provs)
        structure = 0.35 * has_own + 0.25 * (conc >= 0.6) + 0.2 * (jac >= 0.3) + 0.2 * has_inv
        # Network risk: how suspicious the members are (rules), how many of them, how tightly bound.
        risk = min(100.0, 0.5 * member_risk + 25 * frac_susp + 25 * structure)
        members = set().union(*(ms.get(p, set()) for p in provs))
        nc = claims[claims.provider_id.isin(provs)]
        facs = sorted(set(ctx.providers[ctx.providers.provider_id.isin(provs)].facility_id.dropna()))
        owned = ctx.relationships[(ctx.relationships.relationship_type == "OWNS")
                                  & ctx.relationships.source_id.isin(provs)].target_id.tolist()
        facs = sorted(set(facs) | set(owned))
        groups = sorted(set(ctx.providers[ctx.providers.provider_id.isin(provs)].ownership_group.dropna())
                        - {g for g in ctx.providers.ownership_group.dropna() if str(g).startswith("IND-")})
        signals = []
        if has_own:
            signals.append("Ownership links between members carry referral flow")
        if conc >= 0.6:
            signals.append(f"Referral flow concentration up to {conc:.0%}")
        if jac >= 0.3:
            signals.append(f"Heavily shared member panel (Jaccard {jac:.2f})")
        if has_inv:
            signals.append("Member(s) previously investigated")
        if frac_susp:
            signals.append(f"{sum(p in susp for p in provs)} of {len(provs)} providers have elevated rule risk")
        networks.append({
            "provider_ids": provs, "facility_ids": facs, "ownership_groups": groups,
            "member_count": len(members), "claim_count": int(len(nc)),
            "total_billed": round(float(nc.claim_amount.sum()), 2),
            "density": round(float(nx.density(sub)), 3), "risk_score": round(risk, 1),
            "signals": signals, "member_risk": round(member_risk, 1), "frac_suspicious": round(frac_susp, 3),
            "max_referral_share": round(conc, 3), "max_jaccard": round(jac, 3),
            "edges": [{"source": a, "target": b, **d} for a, b, d in e],
        })
    networks.sort(key=lambda n: -n["risk_score"])
    for i, n in enumerate(networks, 1):
        n["network_id"] = f"NET-{i:03d}"
        n["summary"] = (f"{len(n['provider_ids'])} providers, {len(n['facility_ids'])} facilities, "
                        f"{n['member_count']} members, {n['claim_count']} claims (${n['total_billed']:,.0f}). "
                        + ("; ".join(n["signals"]) if n["signals"] else "No elevated signals."))
        for p in n["provider_ids"]:
            provider_network[p] = n["network_id"]
    net_risk = {n["network_id"]: n["risk_score"] for n in networks}

    # ---- per-provider graph features
    rows = []
    shared_fac = ctx.providers.groupby("facility_id").provider_id.transform("size") - 1
    shared_fac = dict(zip(ctx.providers.provider_id, shared_fac))
    for p in ctx.providers.provider_id:
        pn = nid("Provider", p)
        nbrs = list(h.neighbors(p)) if p in h else []
        susp_n = sum(n in susp for n in nbrs)
        comp_size = len(nx.node_connected_component(h, p)) if p in h else 1
        own_tie = any(h.edges[p, n].get("ownership") for n in nbrs)
        ego_density = nx.density(h.subgraph([p] + nbrs)) if nbrs else 0.0
        netid = provider_network.get(p)
        n_risk = net_risk.get(netid, 0.0)
        # Ego score: suspicious neighbours and ownership-with-flow around this provider
        ego = 100 * min(1.0, 0.3 * susp_n + 0.4 * own_tie)
        graph_risk = round(0.7 * n_risk + 0.3 * ego, 1) if (netid or nbrs) else 0.0
        rows.append({"provider_id": p, "network_degree": int(eg.degree(pn)) if pn in eg else 0,
                     "tie_degree": len(nbrs), "suspicious_neighbors": int(susp_n),
                     "shared_facility_count": int(shared_fac.get(p, 0)), "component_size": int(comp_size),
                     "ego_density": round(float(ego_density), 3), "ownership_tie": bool(own_tie),
                     "network_id": netid, "network_risk_score": float(n_risk), "graph_risk": graph_risk})
    feats = pd.DataFrame(rows).set_index("provider_id")
    return GraphResults(entity_graph=eg, tie_graph=h, provider_features=feats, networks=networks,
                        graph_risk=feats.graph_risk, provider_network=provider_network)
