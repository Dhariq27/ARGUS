"""Synthetic healthcare claims generator for ClaimShield Nexus.

ALL DATA PRODUCED HERE IS SYNTHETIC. No real patients, members, providers,
facilities or places are represented. Locations are fictional points on a
kilometre grid.

The generator produces two layers:

A. Normal behaviour
   - Referring providers (primary care, orthopedics, cardiology, ER) see
     members and order downstream services through referrals.
   - Ordered services (lab, imaging, PT, DME, home health, ...) are billed by
     the receiving provider with `referral_provider_id` pointing back to a real
     referral record.
   - Self-referred care (behavioural health, pharmacy, ambulance, ER).
   - Realistic noise: denied-then-resubmitted claims, a few benign duplicates,
     busy-but-legitimate providers.

B. Injected suspicious behaviour, with ground truth
   - A demo referral/ownership ring (P0101 -> P0102 -> P0103, F010/F011).
   - A secondary DME / home-health ring (P0201 -> P0202, P0203).
   - Individual providers with duplicate billing, upcoding, unbundling,
     phantom services, impossible timing, excessive utilisation, rapid growth.
   - Borderline providers (label 0) with a single mild deviation, so the
     system has to express uncertainty instead of escalating everything.

Ground truth is written to separate files (`ground_truth_providers.csv`,
`ground_truth_claims.csv`) and is only ever used for evaluation, never as a
detection input.
"""
from __future__ import annotations

import json
import math
from dataclasses import asdict, dataclass, field
from datetime import date, timedelta
from pathlib import Path

import numpy as np
import pandas as pd

from ml.catalog import (BUNDLES, DIAGNOSES_BY_CATEGORY, EM_LEVELS, NORMAL_EM_DIST, PROCEDURES,
                        SPECIALTIES)

WINDOW_START = date(2025, 10, 1)
WINDOW_END = date(2026, 9, 30)      # analysis "as-of" date
WINDOW_DAYS = (WINDOW_END - WINDOW_START).days

FIRST_NAMES = ["Avery", "Jordan", "Riley", "Morgan", "Casey", "Quinn", "Rowan", "Harper", "Emerson",
               "Finley", "Sage", "Reese", "Dakota", "Hayden", "Skyler", "Parker", "Elliot", "Logan",
               "Cameron", "Drew", "Kendall", "Marlow", "Peyton", "Remy", "Shiloh", "Tatum", "Blair",
               "Corin", "Ellis", "Jules"]
LAST_NAMES = ["Ashdown", "Brightwater", "Coldbrook", "Dunmore", "Elmsworth", "Fairhaven", "Greystone",
              "Hollowell", "Ivescroft", "Juniper", "Kestrel", "Larkspur", "Merriweather", "Northcott",
              "Oakhurst", "Pennington", "Quillfeather", "Ravensworth", "Stonebridge", "Thistlewood",
              "Underhill", "Valemont", "Whitlock", "Yarrowby", "Ashcombe", "Birchfield", "Copperfield",
              "Driftwood", "Evergreen", "Foxglove"]
TOWN_PARTS_A = ["North", "South", "East", "West", "Upper", "Lower", "New", "Old", "Port", "Lake",
                "Glen", "Ash", "Elm", "Oak", "Pine", "Cedar", "Maple", "Willow", "Stone", "River"]
TOWN_PARTS_B = ["haven", "field", "brook", "ridge", "ford", "vale", "wood", "crest", "port", "mere",
                "stead", "ton", "bury", "dale", "moor"]


@dataclass
class GeneratorConfig:
    seed: int = 42
    n_providers: int = 500
    n_members: int = 5000
    n_facilities: int = 100
    n_locations: int = 50
    n_normal_referrals: int = 7500
    grid_km: float = 600.0
    out_dir: str = "data/synthetic"


@dataclass
class GroundTruth:
    providers: dict[str, dict] = field(default_factory=dict)   # provider_id -> info
    claims: dict[str, str] = field(default_factory=dict)       # claim_id -> scenario

    def mark_provider(self, pid: str, scenario: str, label: int = 1, network: str | None = None):
        info = self.providers.setdefault(pid, {"suspicious_label": 0, "scenarios": [], "network_id": None,
                                               "borderline": False})
        info["suspicious_label"] = max(info["suspicious_label"], label)
        if scenario not in info["scenarios"]:
            info["scenarios"].append(scenario)
        if network:
            info["network_id"] = network
        if label == 0:
            info["borderline"] = True


class SyntheticGenerator:
    def __init__(self, config: GeneratorConfig | None = None):
        self.cfg = config or GeneratorConfig()
        self.rng = np.random.default_rng(self.cfg.seed)
        self.claims: list[dict] = []
        self.referrals: list[dict] = []
        self.relationships: list[dict] = []
        self.investigations: list[dict] = []
        self.gt = GroundTruth()
        self._claim_seq = 0
        self._ref_seq = 0

    # ------------------------------------------------------------------ helpers
    def _cid(self) -> str:
        self._claim_seq += 1
        return f"C{self._claim_seq:06d}"

    def _rid(self) -> str:
        self._ref_seq += 1
        return f"R{self._ref_seq:05d}"

    def _rand_date(self, start: date = WINDOW_START, end: date = WINDOW_END, growth: float = 0.0) -> date:
        """Random date in [start, end]. growth>0 skews toward the end (exponential ramp),
        used to simulate rapidly growing billing."""
        span = max((end - start).days, 1)
        if growth <= 0:
            off = int(self.rng.integers(0, span + 1))
        else:
            # inverse-CDF sampling of density proportional to exp(growth * t), t in [0, 1]
            u = self.rng.random()
            t = math.log(1 + u * (math.exp(growth) - 1)) / growth
            off = int(round(t * span))
        return start + timedelta(days=off)

    def _amount(self, code: str, qty: int) -> float:
        base = PROCEDURES[code].base_cost * qty
        return round(float(base * self.rng.lognormal(0, 0.08)), 2)

    def _dx(self, code: str) -> str:
        opts = DIAGNOSES_BY_CATEGORY[PROCEDURES[code].category]
        return str(self.rng.choice(opts))

    def _pick_code(self, specialty: str, em_dist: list[float] | None = None) -> str:
        mix = SPECIALTIES[specialty]["mix"]
        codes = list(mix)
        w = np.array([mix[c] for c in codes], dtype=float)
        code = str(self.rng.choice(codes, p=w / w.sum()))
        if code == "EM":
            code = str(self.rng.choice(EM_LEVELS, p=em_dist or NORMAL_EM_DIST))
        return code

    def _qty(self, code: str) -> int:
        if code == "TH401":
            return int(self.rng.integers(2, 5))
        if code == "AMB603":
            return int(self.rng.integers(3, 25))
        return 1

    def add_claim(self, member_id: str, provider_id: str, service_date: date, code: str,
                  referral_provider_id: str | None = None, qty: int | None = None,
                  status: str | None = None, scenario: str | None = None,
                  facility_id: str | None = None, amount: float | None = None,
                  pos: str | None = None) -> dict:
        prov = self.providers_by_id[provider_id]
        qty = qty if qty is not None else self._qty(code)
        lag = int(self.rng.integers(2, 35))
        sub = min(service_date + timedelta(days=lag), WINDOW_END)
        if status is None:
            days_left = (WINDOW_END - service_date).days
            r = self.rng.random()
            if days_left < 20 and r < 0.25:
                status = "PENDING"
            elif r < 0.04:
                status = "DENIED"
            elif r < 0.05:
                status = "ADJUSTED"
            else:
                status = "PAID"
        claim = {
            "claim_id": self._cid(),
            "member_id": member_id,
            "provider_id": provider_id,
            "facility_id": facility_id or prov["facility_id"],
            "service_date": service_date,
            "submission_date": sub,
            "procedure_code": code,
            "diagnosis_code": self._dx(code),
            "claim_amount": amount if amount is not None else self._amount(code, qty),
            "quantity": qty,
            "place_of_service": pos or SPECIALTIES[prov["specialty"]]["pos"],
            "referral_provider_id": referral_provider_id,
            "status": status,
        }
        self.claims.append(claim)
        if scenario:
            self.gt.claims[claim["claim_id"]] = scenario
        return claim

    def add_referral(self, member_id: str, src: str, dst: str, ref_date: date) -> dict:
        ref = {"referral_id": self._rid(), "member_id": member_id, "referring_provider_id": src,
               "receiving_provider_id": dst, "referral_date": ref_date}
        self.referrals.append(ref)
        return ref

    def _dist(self, loc_a: str, loc_b: str) -> float:
        a, b = self.loc_xy[loc_a], self.loc_xy[loc_b]
        return float(math.hypot(a[0] - b[0], a[1] - b[1]))

    # --------------------------------------------------------------- entities
    def build_locations(self):
        names = set()
        rows = []
        for i in range(1, self.cfg.n_locations + 1):
            while True:
                name = str(self.rng.choice(TOWN_PARTS_A)) + str(self.rng.choice(TOWN_PARTS_B))
                if name not in names:
                    names.add(name)
                    break
            x, y = self.rng.uniform(0, self.cfg.grid_km, 2)
            rows.append({"location_id": f"L{i:02d}", "name": name.capitalize(),
                         "x_km": round(float(x), 1), "y_km": round(float(y), 1)})
        # Keep the demo ring's home towns adjacent and central so the story is clean.
        rows[4].update(x_km=300.0, y_km=300.0)   # L05
        rows[5].update(x_km=312.0, y_km=318.0)   # L06
        self.locations = pd.DataFrame(rows)
        self.loc_xy = {r["location_id"]: (r["x_km"], r["y_km"]) for r in rows}
        loc_ids = list(self.loc_xy)
        self.nearest = {l: sorted(loc_ids, key=lambda o: self._dist(l, o))[:4] for l in loc_ids}

    def build_facilities(self):
        ftypes = sorted({d["facility_type"] for d in SPECIALTIES.values()})
        rows = []
        n_groups = 30
        for i in range(1, self.cfg.n_facilities + 1):
            loc = f"L{((i - 1) % self.cfg.n_locations) + 1:02d}"
            # first facility in each location is a clinic; others rotate through types
            ftype = "Clinic" if i <= self.cfg.n_locations else ftypes[(i * 7) % len(ftypes)]
            group = f"OG{int(self.rng.integers(1, n_groups + 1)):02d}"
            rows.append({"facility_id": f"F{i:03d}", "name": "", "facility_type": ftype,
                         "location": loc, "ownership_group": group})
        df = pd.DataFrame(rows)
        loc_name = dict(zip(self.locations.location_id, self.locations.name))
        df["name"] = [f"{loc_name[l]} {t} #{fid[1:]}" for fid, l, t in zip(df.facility_id, df.location,
                                                                         df.facility_type)]
        # Demo ring facilities
        df.loc[df.facility_id == "F010", ["facility_type", "location", "ownership_group"]] = ["Clinic", "L05", "OG31"]
        df.loc[df.facility_id == "F011", ["facility_type", "location", "ownership_group"]] = [
            "Rehabilitation Center", "L06", "OG31"]
        df.loc[df.facility_id == "F010", "name"] = "Meridian Specialty Clinic #010"
        df.loc[df.facility_id == "F011", "name"] = "Meridian Rehab Center #011"
        # Secondary ring facility
        df.loc[df.facility_id == "F020", ["facility_type", "location", "ownership_group"]] = [
            "DME Warehouse", "L22", "OG32"]
        df.loc[df.facility_id == "F020", "name"] = "Keystone Home Supply #020"
        self.facilities = df
        for r in df.itertuples():
            self.relationships.append(self._rel(r.facility_id, "FACILITY", r.location, "LOCATION", "LOCATED_AT",
                                                date(2015, 1, 1)))
            self.relationships.append(self._rel(r.ownership_group, "OWNERSHIP_GROUP", r.facility_id, "FACILITY",
                                                "OWNS", date(2016, 1, 1)))

    def _rel(self, s, st, t, tt, rtype, start) -> dict:
        return {"relationship_id": f"RL{len(self.relationships) + 1:05d}", "source_id": s, "source_type": st,
                "target_id": t, "target_type": tt, "relationship_type": rtype, "start_date": start}

    def build_providers(self):
        rows = []
        if self.cfg.n_providers < 250:
            raise ValueError("n_providers must be at least 250 (demo scenario provider IDs are fixed)")
        # Scale the reference specialty mix (defined for 500 providers) to the configured size
        base_total = sum(d["count"] for d in SPECIALTIES.values())
        counts = {s: max(1, round(d["count"] * self.cfg.n_providers / base_total)) for s, d in SPECIALTIES.items()}
        largest = max(counts, key=counts.get)
        counts[largest] += self.cfg.n_providers - sum(counts.values())
        specs = []
        for s, n in counts.items():
            specs += [s] * n
        self.rng.shuffle(specs)
        # fixed specialties for scenario providers
        fixed = {"P0101": "Family Practice", "P0102": "Orthopedics", "P0103": "Physical Therapy",
                 "P0201": "Internal Medicine", "P0202": "DME Supplier", "P0203": "Home Health"}
        # swap so specialty counts stay exact
        for pid, spec in fixed.items():
            idx = int(pid[1:]) - 1
            if specs[idx] != spec:
                j = next(k for k, v in enumerate(specs) if v == spec and f"P{k + 1:04d}" not in fixed)
                specs[idx], specs[j] = specs[j], specs[idx]
        fac_by_loc = self.facilities.groupby("location")
        for i in range(1, self.cfg.n_providers + 1):
            pid = f"P{i:04d}"
            spec = specs[i - 1]
            loc = f"L{int(self.rng.integers(1, self.cfg.n_locations + 1)):02d}"
            facs = fac_by_loc.get_group(loc)
            want = SPECIALTIES[spec]["facility_type"]
            match = facs[facs.facility_type == want]
            fac = (match if len(match) else facs).sample(1, random_state=int(self.rng.integers(1e9))).iloc[0]
            independent = self.rng.random() < 0.4
            rows.append({"provider_id": pid,
                         "name": f"{self.rng.choice(FIRST_NAMES)} {self.rng.choice(LAST_NAMES)}"
                                 + (", MD" if spec in ("Family Practice", "Internal Medicine", "Orthopedics",
                                                       "Cardiology", "Emergency Medicine") else ""),
                         "specialty": spec, "location": loc, "facility_id": fac.facility_id,
                         "ownership_group": f"IND-{pid}" if independent else fac.ownership_group,
                         "years_experience": int(self.rng.integers(2, 36))})
        df = pd.DataFrame(rows).set_index("provider_id")
        # Demo ring placement
        df.loc["P0101", ["location", "facility_id", "ownership_group"]] = ["L05", "F010", "OG31"]
        df.loc["P0102", ["location", "facility_id", "ownership_group"]] = ["L05", "F010", "OG31"]
        df.loc["P0103", ["location", "facility_id", "ownership_group"]] = ["L06", "F011", "OG31"]
        df.loc["P0201", ["location", "ownership_group"]] = ["L22", "OG32"]
        df.loc["P0202", ["location", "facility_id", "ownership_group"]] = ["L22", "F020", "OG32"]
        df.loc["P0203", ["location", "facility_id", "ownership_group"]] = ["L22", "F020", "OG32"]
        self.providers = df.reset_index()
        self.providers_by_id = {r["provider_id"]: r for r in self.providers.to_dict("records")}
        for r in self.providers.itertuples():
            self.relationships.append(self._rel(r.provider_id, "PROVIDER", r.facility_id, "FACILITY", "WORKS_AT",
                                                date(2019, 1, 1)))
            self.relationships.append(self._rel(r.provider_id, "PROVIDER", r.location, "LOCATION", "LOCATED_AT",
                                                date(2019, 1, 1)))
        # ~5% of physicians legitimately own their clinic (normal, not suspicious on its own)
        for r in self.providers.sample(frac=0.05, random_state=self.cfg.seed).itertuples():
            if r.provider_id not in fixed:
                self.relationships.append(self._rel(r.provider_id, "PROVIDER", r.facility_id, "FACILITY", "OWNS",
                                                    date(2018, 6, 1)))
        # Ring ownership links
        self.relationships.append(self._rel("P0101", "PROVIDER", "F010", "FACILITY", "OWNS", date(2024, 11, 1)))
        self.relationships.append(self._rel("P0101", "PROVIDER", "F011", "FACILITY", "OWNS", date(2025, 2, 1)))
        self.relationships.append(self._rel("P0201", "PROVIDER", "F020", "FACILITY", "OWNS", date(2025, 1, 15)))
        self.by_spec_loc: dict[tuple[str, str], list[str]] = {}
        for r in self.providers.itertuples():
            self.by_spec_loc.setdefault((r.specialty, r.location), []).append(r.provider_id)

    def build_members(self):
        n = self.cfg.n_members
        locs = [f"L{int(self.rng.integers(1, self.cfg.n_locations + 1)):02d}" for _ in range(n)]
        enroll = [date(2015, 1, 1) + timedelta(days=int(self.rng.integers(0, 3800))) for _ in range(n)]
        df = pd.DataFrame({
            "member_id": [f"M{i:05d}" for i in range(1, n + 1)],
            "age": self.rng.integers(0, 91, n),
            "gender": self.rng.choice(["F", "M"], n),
            "location": locs,
            "enrollment_date": [min(e, date(2025, 6, 1)) for e in enroll],
        })
        # Members recruited into the demo ring live far from the ring clinic.
        far = [l for l in self.loc_xy if self._dist(l, "L05") > 180]
        for i in range(50):
            df.loc[i, "location"] = far[i % len(far)]
        # Recently enrolled members (used for phantom-service injection: billed before enrollment)
        late = df.index[-40:]
        df.loc[late, "enrollment_date"] = [date(2026, 8, 1) + timedelta(days=int(self.rng.integers(0, 50)))
                                           for _ in late]
        self.members = df
        self.member_loc = dict(zip(df.member_id, df.location))
        self.members_by_loc: dict[str, list[str]] = {}
        normal_pool = df.iloc[50:-40]   # exclude ring members & late enrollees from normal sampling
        for r in normal_pool.itertuples():
            self.members_by_loc.setdefault(r.location, []).append(r.member_id)

    # ------------------------------------------------------------ normal care
    def _local_member(self, loc: str) -> str:
        pool_locs = self.nearest[loc][:2] if self.rng.random() < 0.85 else self.nearest[loc]
        l = str(self.rng.choice(pool_locs))
        pool = self.members_by_loc.get(l) or self.members_by_loc[loc]
        return str(self.rng.choice(pool))

    def _receiver_candidates(self, spec: str, loc: str) -> list[str]:
        cands = []
        for l in self.nearest[loc]:
            cands += [p for p in self.by_spec_loc.get((spec, l), []) if p not in RESERVED]
        if not cands:   # widen search
            cands = [p for p in self.providers[self.providers.specialty == spec].provider_id if p not in RESERVED][:8]
        return cands

    def episode(self, receiver: str, member: str, start: date, referrer: str | None,
                scenario: str | None = None, intensity: float = 1.0, em_dist=None) -> list[dict]:
        """Claims a receiving provider bills for one referral episode."""
        spec = self.providers_by_id[receiver]["specialty"]
        out = []
        d = start + timedelta(days=int(self.rng.integers(1, 15)))
        if d > WINDOW_END:
            return out
        if spec == "Physical Therapy":
            out.append(self.add_claim(member, receiver, d, "TH402", referrer, scenario=scenario))
            for _ in range(int(self.rng.integers(1, 5) * intensity)):
                d += timedelta(days=int(self.rng.integers(2, 6)))
                if d > WINDOW_END:
                    break
                out.append(self.add_claim(member, receiver, d, "TH401", referrer, scenario=scenario))
        elif spec in ("Home Health",):
            for _ in range(int(self.rng.integers(2, 5) * intensity)):
                out.append(self.add_claim(member, receiver, d, self._pick_code(spec), referrer, scenario=scenario))
                d += timedelta(days=int(self.rng.integers(3, 9)))
                if d > WINDOW_END:
                    break
        elif spec == "Behavioral Health":
            for _ in range(int(self.rng.integers(1, 4) * intensity)):
                out.append(self.add_claim(member, receiver, d, self._pick_code(spec), referrer, scenario=scenario))
                d += timedelta(days=int(self.rng.integers(6, 15)))
                if d > WINDOW_END:
                    break
        elif spec in ("Orthopedics", "Cardiology"):
            n = int(self.rng.integers(1, 3) * intensity)
            for _ in range(max(n, 1)):
                out.append(self.add_claim(member, receiver, d, self._pick_code(spec, em_dist), referrer,
                                          scenario=scenario))
                d += timedelta(days=int(self.rng.integers(7, 30)))
                if d > WINDOW_END:
                    break
        else:  # Laboratory, Radiology, DME: single service
            out.append(self.add_claim(member, receiver, d, self._pick_code(spec), referrer, scenario=scenario))
            if spec == "Laboratory" and self.rng.random() < 0.15:
                other = "LB210" if out[-1]["procedure_code"] == "LB200" else "LB200"
                out.append(self.add_claim(member, receiver, d, other, referrer, scenario=scenario))
        return out

    def build_normal_care(self):
        referrer_specs = {s: d["refers_to"] for s, d in SPECIALTIES.items() if d["refers_to"]}
        referrers = self.providers[self.providers.specialty.isin(referrer_specs)]
        referrers = referrers[~referrers.provider_id.isin(RESERVED)]
        # each referrer gets a share of normal referrals (log-normal practice size)
        sizes = self.rng.lognormal(0, 0.45, len(referrers))
        counts = np.maximum(3, np.round(sizes / sizes.sum() * self.cfg.n_normal_referrals)).astype(int)
        # each referrer has a personal preference ordering over candidate receivers
        for (_, ref), n in zip(referrers.iterrows(), counts):
            prefs: dict[str, list[str]] = {}
            weights = referrer_specs[ref.specialty]
            specs, w = list(weights), np.array(list(weights.values()))
            made = 0
            while made < n:
                member = self._local_member(ref.location)
                rdate = self._rand_date(WINDOW_START, WINDOW_END - timedelta(days=5))
                # the referring visit itself; one visit may produce several orders/referrals
                self.add_claim(member, ref.provider_id, rdate, self._pick_code(ref.specialty))
                n_orders = 1 + int(self.rng.poisson(0.7))
                for spec in self.rng.choice(specs, size=n_orders, p=w / w.sum()):
                    made += 1
                    self._refer(ref, member, rdate, str(spec), prefs)
        self._self_referred_care()

    def _refer(self, ref, member: str, rdate: date, spec: str, prefs: dict[str, list[str]]) -> None:
        """Create one normal referral. Each referrer has a personal preference ordering over nearby
        receivers (Zipf weights), so normal referral concentration is moderate, not extreme."""
        if spec not in prefs:
            c = self._receiver_candidates(spec, ref.location)
            self.rng.shuffle(c)
            prefs[spec] = c
        cands = prefs[spec]
        zipf = 1.0 / np.arange(1, len(cands) + 1) ** 1.1
        recv = str(self.rng.choice(cands, p=zipf / zipf.sum()))
        self.add_referral(member, ref.provider_id, recv, rdate)
        self.episode(recv, member, rdate, ref.provider_id)

    def _self_referred_care(self) -> None:
        """Self-referred / non-ordered volume."""
        for r in self.providers.itertuples():
            if r.provider_id in RESERVED:
                continue
            vol = SPECIALTIES[r.specialty]["volume"]
            if not vol:
                continue
            n = int(self.rng.poisson(vol * self.rng.lognormal(0, 0.3)))
            for _ in range(n):
                member = self._local_member(r.location)
                d = self._rand_date()
                code = self._pick_code(r.specialty)
                if r.specialty == "Ambulance":
                    self.add_claim(member, r.provider_id, d, code)
                    self.add_claim(member, r.provider_id, d, "AMB603")
                elif r.specialty == "Pharmacy":
                    # prescriber recorded on the pharmacy claim (not a referral)
                    prescriber = str(self.rng.choice(self._receiver_candidates("Family Practice", r.location)))
                    self.add_claim(member, r.provider_id, d, code, prescriber)
                else:
                    self.add_claim(member, r.provider_id, d, code)

    def add_realistic_noise(self):
        """Benign artefacts that a naive detector would flag: denied-then-resubmitted claims
        (excluded by the duplicate rule) and a small number of benign paid duplicates."""
        base = [c for c in self.claims if c["provider_id"] not in RESERVED]
        idx = self.rng.choice(len(base), size=int(0.006 * len(base)), replace=False)
        for k, i in enumerate(idx):
            c = base[int(i)]
            first_status = "DENIED" if k % 4 else "PAID"   # 1 in 4 stays a benign paid duplicate
            c["status"] = first_status
            new = dict(c)
            new["claim_id"] = self._cid()
            new["submission_date"] = min(c["submission_date"] + timedelta(days=int(self.rng.integers(10, 40))),
                                         WINDOW_END)
            new["status"] = "PAID"
            self.claims.append(new)

    # ------------------------------------------------------ injected scenarios
    def inject_demo_ring(self):
        """P0101 (family practice, owns F010 & F011) steers referrals to P0102 (orthopedics at F010),
        which refers on to P0103 (PT at F011). Recruited members M00001-M00050 live far away.
        Volume ramps up sharply over the last quarter, with duplicates and high-value codes."""
        net = "NET-DEMO-01"
        for pid, sc in [("P0101", "referral_concentration"), ("P0102", "excessive_utilization"),
                        ("P0103", "excessive_utilization")]:
            self.gt.mark_provider(pid, sc, network=net)
        self.gt.mark_provider("P0101", "shared_ownership", network=net)
        self.gt.mark_provider("P0102", "duplicate_billing", network=net)
        self.gt.mark_provider("P0102", "upcoding", network=net)
        self.gt.mark_provider("P0102", "rapid_growth", network=net)
        self.gt.mark_provider("P0103", "impossible_timing", network=net)
        self.gt.mark_provider("P0103", "rapid_growth", network=net)

        ring_members = [f"M{i:05d}" for i in range(1, 51)]
        upcode = [0.0, 0.02, 0.08, 0.30, 0.60]
        pt_days: list[date] = []
        # P0101 also has a normal-looking local practice so it is not trivially an outlier on volume
        loc = "L05"
        others = [p for p in self._receiver_candidates("Laboratory", loc)][:3]
        for _ in range(140):
            m = self._local_member(loc)
            d = self._rand_date()
            self.add_claim(m, "P0101", d, self._pick_code("Family Practice"))
            if self.rng.random() < 0.15:     # a few normal referrals elsewhere
                recv = str(self.rng.choice(others))
                self.add_referral(m, "P0101", recv, d)
                self.episode(recv, m, d, "P0101")
        for rnd in range(3):                     # repeated cycles through recruited members
            for m in ring_members:
                if self.rng.random() < 0.45:
                    continue
                d = self._rand_date(growth=3.2)
                self.add_claim(m, "P0101", d, str(self.rng.choice(["EM104", "EM105"])), scenario="ring_visit",
                               facility_id="F010")
                self.add_referral(m, "P0101", "P0102", d)
                # P0102: high-value orthopedic work-up billed at F010
                d2 = min(d + timedelta(days=int(self.rng.integers(1, 6))), WINDOW_END)
                codes = [self._pick_code("Orthopedics", upcode), "IMG303"]
                if self.rng.random() < 0.35:
                    codes.append("SUR981")
                if self.rng.random() < 0.5:
                    codes.append("DME704")
                for code in codes:
                    c = self.add_claim(m, "P0102", d2, code, "P0101", scenario="ring_high_value", facility_id="F010")
                    if self.rng.random() < 0.28:   # duplicate billing
                        dup = dict(c)
                        dup["claim_id"] = self._cid()
                        dup["submission_date"] = min(c["submission_date"] + timedelta(days=int(self.rng.integers(5, 25))),
                                                     WINDOW_END)
                        dup["status"] = "PAID"
                        dup["claim_amount"] = round(c["claim_amount"] * float(self.rng.uniform(0.995, 1.005)), 2)
                        self.claims.append(dup)
                        self.gt.claims[dup["claim_id"]] = "duplicate_billing"
                # P0102 -> P0103 physical therapy, many sessions, crammed into the same days
                self.add_referral(m, "P0102", "P0103", d2)
                d3 = d2
                for s in range(int(self.rng.integers(4, 8))):
                    d3 = d3 + timedelta(days=int(self.rng.integers(1, 4)))
                    if d3 > WINDOW_END:
                        break
                    if pt_days and self.rng.random() < 0.55:
                        d3 = pt_days[int(self.rng.integers(max(0, len(pt_days) - 15), len(pt_days)))]
                    pt_days.append(d3)
                    code = "TH402" if s == 0 else "TH401"
                    self.add_claim(m, "P0103", d3, code, "P0102", qty=None if code == "TH402" else int(self.rng.integers(4, 7)),
                                   scenario="ring_pt", facility_id="F011")
        # P0101 also refers a few normal members to P0102 (blends in)
        for _ in range(15):
            m = self._local_member(loc)
            d = self._rand_date(growth=2.0)
            self.add_claim(m, "P0101", d, self._pick_code("Family Practice"))
            self.add_referral(m, "P0101", "P0102", d)
            self.episode("P0102", m, d, "P0101", scenario="ring_high_value", em_dist=upcode)

        # historical investigation of the ring
        self.investigations.append({"investigation_id": "INV-0001", "case_id": "HIST-2025-014", "provider_id": "P0102",
                                    "claim_id": None, "opened_date": date(2025, 3, 18), "status": "CLOSED",
                                    "outcome": "Potential FWA", "severity": "HIGH",
                                    "investigator_notes": "Synthetic record. Prior review of MRI ordering frequency "
                                                          "found undocumented medical necessity; partial recoupment "
                                                          "and provider education."})
        self.investigations.append({"investigation_id": "INV-0002", "case_id": "HIST-2025-031", "provider_id": "P0103",
                                    "claim_id": None, "opened_date": date(2025, 6, 2), "status": "CLOSED",
                                    "outcome": "Insufficient evidence", "severity": "LOW",
                                    "investigator_notes": "Synthetic record. Tip regarding therapy session length; "
                                                          "records request returned incomplete."})

    def inject_dme_ring(self):
        """P0201 (internal medicine, owns F020) steers DME and home-health orders to P0202/P0203
        (both at F020, same ownership group). Many items go to members with no supporting visit."""
        net = "NET-DEMO-02"
        self.gt.mark_provider("P0201", "referral_concentration", network=net)
        self.gt.mark_provider("P0201", "shared_ownership", network=net)
        self.gt.mark_provider("P0202", "phantom_services", network=net)
        self.gt.mark_provider("P0203", "phantom_services", network=net)
        self.gt.mark_provider("P0203", "excessive_utilization", network=net)
        loc = "L22"
        for _ in range(90):   # normal-looking practice
            m = self._local_member(loc)
            d = self._rand_date()
            self.add_claim(m, "P0201", d, self._pick_code("Internal Medicine"))
            if self.rng.random() < 0.25:
                recv = str(self.rng.choice(self._receiver_candidates("Laboratory", loc)))
                self.add_referral(m, "P0201", recv, d)
                self.episode(recv, m, d, "P0201")
        for _ in range(110):
            m = self._local_member(loc)
            d = self._rand_date(growth=1.5)
            self.add_claim(m, "P0201", d, "EM103")
            recv = "P0202" if self.rng.random() < 0.55 else "P0203"
            self.add_referral(m, "P0201", recv, d)
            self.episode(recv, m, d, "P0201", scenario="dme_ring", intensity=1.6)
        # phantom: billed items with no order and no visit; some to not-yet-enrolled members
        late_members = list(self.members.member_id.iloc[-40:])
        for i in range(70):
            m = late_members[i % 40] if i < 30 else self._local_member(loc)
            pid = "P0202" if i % 2 == 0 else "P0203"
            d = self._rand_date(date(2026, 3, 1), WINDOW_END - timedelta(days=10))
            if m in late_members:
                d = min(d, date(2026, 7, 25))
            code = self._pick_code(self.providers_by_id[pid]["specialty"])
            fake_ref = "P0201" if i % 3 == 0 else None   # cites an order that does not exist
            self.add_claim(m, pid, d, code, fake_ref, scenario="phantom_services")
        self.investigations.append({"investigation_id": "INV-0003", "case_id": "HIST-2024-077", "provider_id": "P0202",
                                    "claim_id": None, "opened_date": date(2024, 10, 9), "status": "CLOSED",
                                    "outcome": "Potential FWA", "severity": "HIGH",
                                    "investigator_notes": "Synthetic record. Delivery confirmations missing for "
                                                          "several hospital beds; recoupment requested."})

    def _pick_individuals(self, specialties: list[str], n: int) -> list[str]:
        pool = self.providers[self.providers.specialty.isin(specialties)
                              & ~self.providers.provider_id.isin(RESERVED)
                              & ~self.providers.provider_id.isin(list(self.gt.providers))].provider_id.tolist()
        picks = [str(p) for p in self.rng.choice(pool, size=n, replace=False)]
        return picks

    def _provider_claims(self, pid: str) -> list[dict]:
        return [c for c in self.claims if c["provider_id"] == pid]

    def inject_individuals(self):
        inv_no = 10
        # 1. Duplicate billing
        for pid in self._pick_individuals(["Radiology", "Cardiology", "Laboratory", "Home Health", "Orthopedics"], 5):
            self.gt.mark_provider(pid, "duplicate_billing")
            base = [c for c in self._provider_claims(pid) if c["status"] == "PAID"]
            k = max(4, int(len(base) * self.rng.uniform(0.18, 0.3)))
            for c in self.rng.choice(base, size=min(k, len(base)), replace=False):
                dup = dict(c)
                dup["claim_id"] = self._cid()
                dup["submission_date"] = min(c["submission_date"] + timedelta(days=int(self.rng.integers(3, 30))),
                                             WINDOW_END)
                dup["status"] = "PAID"
                self.claims.append(dup)
                self.gt.claims[dup["claim_id"]] = "duplicate_billing"
        # 2. Upcoding: shift E&M levels toward 4/5
        up = [0.0, 0.03, 0.12, 0.35, 0.50]
        for pid in self._pick_individuals(["Family Practice", "Internal Medicine", "Orthopedics", "Cardiology"], 6):
            self.gt.mark_provider(pid, "upcoding")
            for c in self._provider_claims(pid):
                if c["procedure_code"] in EM_LEVELS:
                    new = str(self.rng.choice(EM_LEVELS, p=up))
                    if new != c["procedure_code"]:
                        c["procedure_code"] = new
                        c["claim_amount"] = self._amount(new, 1)
                        self.gt.claims[c["claim_id"]] = "upcoding"
        # 3. Unbundling: labs bill panel components separately
        for pid in self._pick_individuals(["Laboratory"], 4):
            self.gt.mark_provider(pid, "unbundling")
            for c in list(self._provider_claims(pid)):
                if c["procedure_code"] in BUNDLES and self.rng.random() < 0.65:
                    comps = sorted(BUNDLES[c["procedure_code"]])
                    first = comps[0]
                    c["procedure_code"] = first
                    c["claim_amount"] = self._amount(first, 1)
                    self.gt.claims[c["claim_id"]] = "unbundling"
                    for comp in comps[1:]:
                        self.add_claim(c["member_id"], pid, c["service_date"], comp, c["referral_provider_id"],
                                       status="PAID", scenario="unbundling")
        # 4. Phantom services: ordered services with no supporting order / before enrollment
        late_members = list(self.members.member_id.iloc[-40:])
        for pid in self._pick_individuals(["DME Supplier", "Home Health", "Laboratory"], 3):
            self.gt.mark_provider(pid, "phantom_services")
            spec = self.providers_by_id[pid]["specialty"]
            n = max(12, int(len(self._provider_claims(pid)) * 0.4))
            for i in range(n):
                m = late_members[int(self.rng.integers(0, 40))] if i % 3 == 0 else \
                    self._local_member(self.providers_by_id[pid]["location"])
                d = self._rand_date(date(2026, 1, 1), date(2026, 7, 25))
                self.add_claim(m, pid, d, self._pick_code(spec), None, status="PAID", scenario="phantom_services")
        # 5. Impossible timing: > 16 provider-hours billed on single days; ambulance far-apart trips
        for pid in self._pick_individuals(["Physical Therapy", "Behavioral Health"], 3):
            self.gt.mark_provider(pid, "impossible_timing")
            spec = self.providers_by_id[pid]["specialty"]
            loc = self.providers_by_id[pid]["location"]
            for _ in range(int(self.rng.integers(6, 11))):
                d = self._rand_date(date(2026, 2, 1))
                for _ in range(int(self.rng.integers(14, 22))):
                    code = "BH502" if spec == "Behavioral Health" else "TH401"
                    qty = 1 if code == "BH502" else 4
                    self.add_claim(self._local_member(loc), pid, d, code, None, qty=qty, status="PAID",
                                   scenario="impossible_timing")
        for pid in self._pick_individuals(["Ambulance", "Home Health"], 2):
            self.gt.mark_provider(pid, "impossible_timing")
            spec = self.providers_by_id[pid]["specialty"]
            far = [l for l in self.loc_xy if self._dist(l, self.providers_by_id[pid]["location"]) > 350]
            for _ in range(14):
                m = self._local_member(self.providers_by_id[pid]["location"])
                d = self._rand_date(date(2026, 1, 1))
                code = self._pick_code(spec)
                # same member, same day, billed in two places hundreds of km apart
                self.add_claim(m, pid, d, code, None, status="PAID", scenario="impossible_timing")
                other_fac = self.facilities[self.facilities.location == str(self.rng.choice(far))].facility_id.iloc[0]
                self.add_claim(m, pid, d, code, None, status="PAID", scenario="impossible_timing",
                               facility_id=other_fac)
        # 6. Excessive utilisation: 3-4x peer volume
        for pid in self._pick_individuals(["Behavioral Health", "Cardiology", "Radiology", "Pharmacy"], 4):
            self.gt.mark_provider(pid, "excessive_utilization")
            base = self._provider_claims(pid)
            spec = self.providers_by_id[pid]["specialty"]
            loc = self.providers_by_id[pid]["location"]
            for _ in range(int(len(base) * self.rng.uniform(2.2, 3.2)) + 25):
                self.add_claim(self._local_member(loc), pid, self._rand_date(growth=1.0), self._pick_code(spec),
                               None, status="PAID", scenario="excessive_utilization")
        # 7. Rapid billing growth (specialty drugs ramping up in last quarter)
        for pid in self._pick_individuals(["Pharmacy", "Home Health", "Physical Therapy"], 3):
            self.gt.mark_provider(pid, "rapid_growth")
            spec = self.providers_by_id[pid]["specialty"]
            loc = self.providers_by_id[pid]["location"]
            code = "RX903" if spec == "Pharmacy" else None
            for _ in range(int(self.rng.integers(45, 70))):
                d = self._rand_date(date(2026, 6, 1), growth=2.5)
                self.add_claim(self._local_member(loc), pid, d, code or self._pick_code(spec), None, status="PAID",
                               scenario="rapid_growth")

        # Historical investigations for about half of the suspicious individuals
        susp = [p for p, i in self.gt.providers.items() if i["suspicious_label"] == 1 and not i["network_id"]]
        outcomes = [("Substantiated", "HIGH"), ("Potential FWA", "HIGH"), ("Education letter issued", "MEDIUM"),
                    ("Insufficient evidence", "LOW")]
        for pid in self.rng.choice(susp, size=len(susp) // 2, replace=False):
            o, s = outcomes[int(self.rng.integers(0, len(outcomes)))]
            self.investigations.append(self._hist(inv_no, str(pid), o, s))
            inv_no += 1
        self._inv_no = inv_no

    def _hist(self, n: int, pid: str, outcome: str, sev: str) -> dict:
        d = date(2023, 6, 1) + timedelta(days=int(self.rng.integers(0, 800)))
        return {"investigation_id": f"INV-{n:04d}", "case_id": f"HIST-{d.year}-{n:03d}", "provider_id": pid,
                "claim_id": None, "opened_date": d, "status": "CLOSED", "outcome": outcome, "severity": sev,
                "investigator_notes": f"Synthetic historical record. Outcome: {outcome.lower()}."}

    def inject_borderline(self):
        """Label-0 providers with a single mild, explainable deviation. A good system should give
        these LOW/MEDIUM evidence strength and recommend monitoring, not escalation."""
        # Busy but legitimate (1.6-1.9x volume, normal mix)
        for pid in self._pick_individuals(["Behavioral Health", "Pharmacy", "Emergency Medicine"], 4):
            self.gt.mark_provider(pid, "borderline_high_volume", label=0)
            base = self._provider_claims(pid)
            spec = self.providers_by_id[pid]["specialty"]
            for _ in range(int(len(base) * self.rng.uniform(0.6, 0.9))):
                self.add_claim(self._local_member(self.providers_by_id[pid]["location"]), pid, self._rand_date(),
                               self._pick_code(spec))
        # Slightly high-complexity coding (sicker panel)
        mild = [0.03, 0.15, 0.37, 0.30, 0.15]
        for pid in self._pick_individuals(["Family Practice", "Internal Medicine"], 4):
            self.gt.mark_provider(pid, "borderline_coding", label=0)
            for c in self._provider_claims(pid):
                if c["procedure_code"] in EM_LEVELS:
                    c["procedure_code"] = str(self.rng.choice(EM_LEVELS, p=mild))
                    c["claim_amount"] = self._amount(c["procedure_code"], 1)
        # Prior investigation that found nothing (illustrates historical bias)
        for pid in self._pick_individuals(["Radiology", "Home Health", "Orthopedics", "Cardiology"], 6):
            self.gt.mark_provider(pid, "borderline_prior_investigation", label=0)
            outcome = str(self.rng.choice(["No issue identified", "Insufficient evidence"]))
            self.investigations.append(self._hist(self._inv_no, pid, outcome, "LOW"))
            self._inv_no += 1

    # ------------------------------------------------------------------- run
    def generate(self) -> dict[str, pd.DataFrame]:
        self.build_locations()
        self.build_facilities()
        self.build_providers()
        self.build_members()
        self.build_normal_care()
        self.add_realistic_noise()
        self.inject_demo_ring()
        self.inject_dme_ring()
        self.inject_individuals()
        self.inject_borderline()

        claims = pd.DataFrame(self.claims).sort_values(["service_date", "claim_id"]).reset_index(drop=True)
        referrals = pd.DataFrame(self.referrals)
        rels = pd.DataFrame(self.relationships)
        # Aggregate referral flows as REFERRED_TO relationships (first referral date)
        flows = referrals.groupby(["referring_provider_id", "receiving_provider_id"]).referral_date.min().reset_index()
        for r in flows.itertuples():
            self.relationships.append(self._rel(r.referring_provider_id, "PROVIDER", r.receiving_provider_id,
                                                "PROVIDER", "REFERRED_TO", r.referral_date))
        rels = pd.DataFrame(self.relationships)

        gt_rows = []
        for pid in self.providers.provider_id:
            info = self.gt.providers.get(pid, {"suspicious_label": 0, "scenarios": [], "network_id": None,
                                               "borderline": False})
            gt_rows.append({"provider_id": pid, "suspicious_label": info["suspicious_label"],
                            "scenarios": ";".join(info["scenarios"]), "network_id": info["network_id"],
                            "borderline": info["borderline"]})
        gt_claims = pd.DataFrame([{"claim_id": k, "injected_scenario": v} for k, v in self.gt.claims.items()])

        return {
            "claims": claims,
            "providers": self.providers,
            "members": self.members,
            "facilities": self.facilities,
            "locations": self.locations,
            "referrals": referrals,
            "relationships": rels,
            "investigations": pd.DataFrame(self.investigations),
            "ground_truth_providers": pd.DataFrame(gt_rows),
            "ground_truth_claims": gt_claims,
        }


RESERVED = {"P0101", "P0102", "P0103", "P0201", "P0202", "P0203"}


def write_dataset(tables: dict[str, pd.DataFrame], out_dir: str | Path, config: GeneratorConfig) -> Path:
    out = Path(out_dir)
    out.mkdir(parents=True, exist_ok=True)
    for name, df in tables.items():
        df.to_csv(out / f"{name}.csv", index=False)
    meta = {"generator_config": asdict(config), "window_start": str(WINDOW_START), "as_of_date": str(WINDOW_END),
            "row_counts": {k: int(len(v)) for k, v in tables.items()},
            "notice": "SYNTHETIC DATA - no real patients, members, providers or facilities."}
    (out / "metadata.json").write_text(json.dumps(meta, indent=2))
    return out


def generate(config: GeneratorConfig | None = None) -> dict[str, pd.DataFrame]:
    return SyntheticGenerator(config).generate()
