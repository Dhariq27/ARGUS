"""Shared synthetic reference catalog.

Every code below is SYNTHETIC. Procedure codes deliberately do not use real
CPT/HCPCS numbering so nothing here can be mistaken for a real fee schedule.
Diagnosis codes reuse a handful of public ICD-10-CM category codes purely for
readability; no real patient data is involved.

Both the data generator and the rule engine import this module, so the
"normal" behaviour the generator simulates and the expectations the rules test
against come from one place.
"""
from __future__ import annotations

from dataclasses import dataclass


@dataclass(frozen=True)
class Procedure:
    code: str
    description: str
    category: str          # service line (professional, lab, imaging, ...)
    base_cost: float       # typical allowed amount per unit, USD
    minutes: int           # typical provider time per unit (0 = not time-based)
    in_person: bool = True # requires member to be physically present


PROCEDURES: dict[str, Procedure] = {p.code: p for p in [
    # Office / outpatient evaluation & management, levels 1-5
    Procedure("EM101", "Office visit, level 1 (minimal)", "professional", 45, 10),
    Procedure("EM102", "Office visit, level 2 (low)", "professional", 80, 20),
    Procedure("EM103", "Office visit, level 3 (moderate)", "professional", 120, 30),
    Procedure("EM104", "Office visit, level 4 (moderate-high)", "professional", 180, 40),
    Procedure("EM105", "Office visit, level 5 (high complexity)", "professional", 250, 60),
    # Laboratory panels and their components (see BUNDLES)
    Procedure("LB200", "Comprehensive metabolic panel", "laboratory", 60, 5, False),
    Procedure("LB201", "Glucose assay", "laboratory", 25, 2, False),
    Procedure("LB202", "Creatinine assay", "laboratory", 25, 2, False),
    Procedure("LB203", "Electrolyte assay", "laboratory", 25, 2, False),
    Procedure("LB204", "Liver enzyme assay", "laboratory", 25, 2, False),
    Procedure("LB210", "Lipid panel", "laboratory", 45, 5, False),
    Procedure("LB211", "Total cholesterol assay", "laboratory", 20, 2, False),
    Procedure("LB212", "HDL cholesterol assay", "laboratory", 20, 2, False),
    Procedure("LB213", "Triglycerides assay", "laboratory", 20, 2, False),
    # Imaging
    Procedure("IMG301", "X-ray, single region", "imaging", 90, 15),
    Procedure("IMG302", "CT scan", "imaging", 450, 30),
    Procedure("IMG303", "MRI scan", "imaging", 1200, 45),
    # Physical therapy (TH401 billed in 15-minute units)
    Procedure("TH401", "Therapeutic exercise, per 15 min", "physical_therapy", 40, 15),
    Procedure("TH402", "Physical therapy evaluation", "physical_therapy", 150, 45),
    # Behavioural health
    Procedure("BH501", "Psychotherapy, 30 min", "behavioral_health", 90, 30),
    Procedure("BH502", "Psychotherapy, 60 min", "behavioral_health", 160, 60),
    Procedure("BH503", "Psychiatric diagnostic evaluation", "behavioral_health", 200, 60),
    # Ambulance
    Procedure("AMB601", "Ambulance transport, basic life support", "ambulance", 450, 60),
    Procedure("AMB602", "Ambulance transport, advanced life support", "ambulance", 850, 75),
    Procedure("AMB603", "Ambulance mileage, per mile", "ambulance", 12, 0),
    # Durable medical equipment
    Procedure("DME701", "Manual wheelchair", "dme", 650, 0, False),
    Procedure("DME702", "Hospital bed", "dme", 1100, 0, False),
    Procedure("DME703", "CPAP device", "dme", 900, 0, False),
    Procedure("DME704", "Knee orthosis (brace)", "dme", 300, 0, False),
    # Home health
    Procedure("HH801", "Home health aide visit", "home_health", 180, 60),
    Procedure("HH802", "Skilled nursing home visit", "home_health", 220, 60),
    # Pharmacy
    Procedure("RX901", "Generic drug fill", "pharmacy", 30, 0, False),
    Procedure("RX902", "Brand drug fill", "pharmacy", 250, 0, False),
    Procedure("RX903", "Specialty drug fill", "pharmacy", 2800, 0, False),
    # Facility
    Procedure("FAC951", "Outpatient facility fee", "facility", 900, 0),
    Procedure("FAC952", "Emergency department visit", "facility", 1500, 120),
    Procedure("FAC953", "Observation stay", "facility", 2200, 0),
    # Surgery / procedures
    Procedure("SUR981", "Knee arthroscopy", "surgery", 3200, 90),
    Procedure("SUR982", "Joint injection", "surgery", 220, 20),
    # Cardiology
    Procedure("CARD991", "Electrocardiogram", "cardiology", 60, 15),
    Procedure("CARD992", "Echocardiogram", "cardiology", 650, 45),
    Procedure("CARD993", "Cardiac stress test (includes ECG)", "cardiology", 900, 60),
]}

EM_LEVELS = ["EM101", "EM102", "EM103", "EM104", "EM105"]
HIGH_EM_LEVELS = {"EM104", "EM105"}

# Bundled ("comprehensive") code -> component codes that should not be billed
# separately for the same member, same provider, same service date.
BUNDLES: dict[str, set[str]] = {
    "LB200": {"LB201", "LB202", "LB203", "LB204"},
    "LB210": {"LB211", "LB212", "LB213"},
    "CARD993": {"CARD991"},
}

# Specialty definitions: procedure mix (code -> weight) and behaviour flags.
#   orders: receives work via referrals/orders (ordered services)
#   refers_to: specialties this specialty refers members to
#   em_mix: uses office-visit levels with the normal distribution
NORMAL_EM_DIST = [0.06, 0.22, 0.40, 0.23, 0.09]

SPECIALTIES: dict[str, dict] = {
    "Family Practice": {
        "mix": {"EM": 0.80, "LB200": 0.04, "LB210": 0.04, "CARD991": 0.06, "SUR982": 0.06},
        "refers_to": {"Laboratory": 0.25, "Radiology": 0.15, "Orthopedics": 0.12, "Cardiology": 0.1,
                      "Physical Therapy": 0.1, "Behavioral Health": 0.1, "DME Supplier": 0.08,
                      "Home Health": 0.1},
        "pos": "Office", "facility_type": "Clinic", "count": 70, "volume": 55,
    },
    "Internal Medicine": {
        "mix": {"EM": 0.82, "LB200": 0.05, "LB210": 0.05, "CARD991": 0.08},
        "refers_to": {"Laboratory": 0.3, "Radiology": 0.15, "Cardiology": 0.15, "Orthopedics": 0.08,
                      "Physical Therapy": 0.07, "Behavioral Health": 0.1, "DME Supplier": 0.07,
                      "Home Health": 0.08},
        "pos": "Office", "facility_type": "Clinic", "count": 60, "volume": 55,
    },
    "Orthopedics": {
        "mix": {"EM": 0.55, "IMG301": 0.18, "IMG303": 0.05, "SUR982": 0.12, "SUR981": 0.04, "DME704": 0.06},
        "refers_to": {"Physical Therapy": 0.55, "Radiology": 0.25, "DME Supplier": 0.2},
        "pos": "Office", "facility_type": "Clinic", "count": 35, "volume": 0, "orders": True,
    },
    "Cardiology": {
        "mix": {"EM": 0.55, "CARD991": 0.2, "CARD992": 0.15, "CARD993": 0.07, "IMG302": 0.03},
        "refers_to": {"Laboratory": 0.6, "Radiology": 0.4},
        "pos": "Office", "facility_type": "Clinic", "count": 30, "volume": 0, "orders": True,
    },
    "Behavioral Health": {
        "mix": {"BH501": 0.45, "BH502": 0.4, "BH503": 0.15},
        "refers_to": {}, "pos": "Office", "facility_type": "Behavioral Health Center",
        "count": 45, "volume": 20, "orders": True,
    },
    "Physical Therapy": {
        "mix": {"TH401": 0.82, "TH402": 0.18},
        "refers_to": {}, "pos": "Outpatient Clinic", "facility_type": "Rehabilitation Center",
        "count": 40, "volume": 0, "orders": True,
    },
    "Laboratory": {
        "mix": {"LB200": 0.55, "LB210": 0.45},
        "refers_to": {}, "pos": "Independent Lab", "facility_type": "Laboratory",
        "count": 25, "volume": 0, "orders": True,
    },
    "Radiology": {
        "mix": {"IMG301": 0.6, "IMG302": 0.25, "IMG303": 0.15},
        "refers_to": {}, "pos": "Outpatient Hospital", "facility_type": "Imaging Center",
        "count": 25, "volume": 0, "orders": True,
    },
    "Ambulance": {
        "mix": {"AMB601": 0.7, "AMB602": 0.3},
        "refers_to": {}, "pos": "Ambulance", "facility_type": "Ambulance Base",
        "count": 25, "volume": 22,
    },
    "DME Supplier": {
        "mix": {"DME701": 0.25, "DME702": 0.15, "DME703": 0.3, "DME704": 0.3},
        "refers_to": {}, "pos": "Home", "facility_type": "DME Warehouse",
        "count": 30, "volume": 0, "orders": True,
    },
    "Home Health": {
        "mix": {"HH801": 0.6, "HH802": 0.4},
        "refers_to": {}, "pos": "Home", "facility_type": "Home Health Agency",
        "count": 35, "volume": 0, "orders": True,
    },
    "Pharmacy": {
        "mix": {"RX901": 0.72, "RX902": 0.25, "RX903": 0.03},
        "refers_to": {}, "pos": "Pharmacy", "facility_type": "Pharmacy",
        "count": 40, "volume": 35,
    },
    "Emergency Medicine": {
        "mix": {"FAC952": 0.6, "FAC953": 0.12, "EM": 0.28},
        "refers_to": {"Radiology": 0.5, "Laboratory": 0.5},
        "pos": "Emergency Room", "facility_type": "Hospital", "count": 40, "volume": 24,
    },
}

# Ordered services must be backed by an order/referral from a treating provider.
ORDERED_SPECIALTIES = {s for s, d in SPECIALTIES.items() if d.get("orders")} - {"Behavioral Health"}

DIAGNOSES_BY_CATEGORY: dict[str, list[str]] = {
    "professional": ["I10", "E11.9", "J06.9", "M54.5", "R51.9", "E78.5"],
    "laboratory": ["E11.9", "E78.5", "Z00.00"],
    "imaging": ["M25.561", "M54.5", "S83.2", "R07.9"],
    "physical_therapy": ["M25.561", "M54.5", "S83.2"],
    "behavioral_health": ["F32.9", "F41.1", "F43.10"],
    "ambulance": ["R07.9", "S06.0", "I21.9"],
    "dme": ["G47.33", "M17.11", "R26.2"],
    "home_health": ["Z74.09", "I50.9", "R26.2"],
    "pharmacy": ["I10", "E11.9", "F32.9", "E78.5"],
    "facility": ["R07.9", "S06.0", "J18.9", "R10.9"],
    "surgery": ["M17.11", "S83.2", "M25.561"],
    "cardiology": ["I10", "R07.9", "I50.9"],
}

PLACES_OF_SERVICE = ["Office", "Outpatient Clinic", "Outpatient Hospital", "Emergency Room",
                     "Independent Lab", "Home", "Ambulance", "Pharmacy", "Telehealth"]

CLAIM_STATUSES = ["PAID", "DENIED", "PENDING", "ADJUSTED"]


def high_cost_codes_for(specialty: str) -> set[str]:
    """Codes in the top cost tier of a specialty's normal mix (>= 75th pct cost)."""
    mix = SPECIALTIES[specialty]["mix"]
    codes = [c for c in mix if c != "EM"] + (EM_LEVELS if "EM" in mix else [])
    costs = sorted(PROCEDURES[c].base_cost for c in codes)
    if not costs:
        return set()
    cutoff = costs[int(0.75 * (len(costs) - 1))]
    return {c for c in codes if PROCEDURES[c].base_cost >= cutoff}
