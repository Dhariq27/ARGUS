"""SQLAlchemy ORM models.

Source tables (claims ... investigations) mirror the uploaded CSVs.
Analysis tables (cases, evidence, case_timeline, provider_scores, claim_flags,
networks, analysis_runs) are fully rebuilt by each analysis run.
audit_logs are append-only and survive re-analysis for cases that still exist.
Ground-truth tables are used only by the evaluation module.
"""
from __future__ import annotations

from datetime import date, datetime

from sqlalchemy import JSON, Boolean, Date, DateTime, Float, ForeignKey, Integer, String, Text
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column, relationship


class Base(DeclarativeBase):
    pass


# ----------------------------------------------------------------- source data
class Claim(Base):
    __tablename__ = "claims"
    claim_id: Mapped[str] = mapped_column(String(20), primary_key=True)
    member_id: Mapped[str] = mapped_column(String(20), index=True)
    provider_id: Mapped[str] = mapped_column(String(20), index=True)
    facility_id: Mapped[str | None] = mapped_column(String(20), index=True, nullable=True)
    service_date: Mapped[date] = mapped_column(Date, index=True)
    submission_date: Mapped[date | None] = mapped_column(Date, nullable=True)
    procedure_code: Mapped[str] = mapped_column(String(20))
    diagnosis_code: Mapped[str | None] = mapped_column(String(20), nullable=True)
    claim_amount: Mapped[float] = mapped_column(Float)
    quantity: Mapped[int] = mapped_column(Integer, default=1)
    place_of_service: Mapped[str | None] = mapped_column(String(40), nullable=True)
    referral_provider_id: Mapped[str | None] = mapped_column(String(20), nullable=True)
    status: Mapped[str] = mapped_column(String(20), default="PAID")


class Provider(Base):
    __tablename__ = "providers"
    provider_id: Mapped[str] = mapped_column(String(20), primary_key=True)
    name: Mapped[str] = mapped_column(String(120))
    specialty: Mapped[str] = mapped_column(String(60), index=True)
    location: Mapped[str | None] = mapped_column(String(20), nullable=True)
    facility_id: Mapped[str | None] = mapped_column(String(20), nullable=True)
    ownership_group: Mapped[str | None] = mapped_column(String(40), nullable=True)
    years_experience: Mapped[int | None] = mapped_column(Integer, nullable=True)


class Member(Base):
    __tablename__ = "members"
    member_id: Mapped[str] = mapped_column(String(20), primary_key=True)
    age: Mapped[int | None] = mapped_column(Integer, nullable=True)
    gender: Mapped[str | None] = mapped_column(String(10), nullable=True)
    location: Mapped[str | None] = mapped_column(String(20), nullable=True)
    enrollment_date: Mapped[date | None] = mapped_column(Date, nullable=True)


class Facility(Base):
    __tablename__ = "facilities"
    facility_id: Mapped[str] = mapped_column(String(20), primary_key=True)
    name: Mapped[str] = mapped_column(String(120))
    facility_type: Mapped[str | None] = mapped_column(String(60), nullable=True)
    location: Mapped[str | None] = mapped_column(String(20), nullable=True)
    ownership_group: Mapped[str | None] = mapped_column(String(40), nullable=True)


class Location(Base):
    """Supporting table (not in the minimum spec): fictional locations on a km grid,
    needed for impossible-travel checks."""
    __tablename__ = "locations"
    location_id: Mapped[str] = mapped_column(String(20), primary_key=True)
    name: Mapped[str] = mapped_column(String(80))
    x_km: Mapped[float] = mapped_column(Float)
    y_km: Mapped[float] = mapped_column(Float)


class Referral(Base):
    __tablename__ = "referrals"
    referral_id: Mapped[str] = mapped_column(String(20), primary_key=True)
    member_id: Mapped[str] = mapped_column(String(20), index=True)
    referring_provider_id: Mapped[str] = mapped_column(String(20), index=True)
    receiving_provider_id: Mapped[str] = mapped_column(String(20), index=True)
    referral_date: Mapped[date] = mapped_column(Date)


class RelationshipRecord(Base):
    __tablename__ = "relationships"
    relationship_id: Mapped[str] = mapped_column(String(20), primary_key=True)
    source_id: Mapped[str] = mapped_column(String(40), index=True)
    source_type: Mapped[str] = mapped_column(String(30))
    target_id: Mapped[str] = mapped_column(String(40), index=True)
    target_type: Mapped[str] = mapped_column(String(30))
    relationship_type: Mapped[str] = mapped_column(String(30))
    start_date: Mapped[date | None] = mapped_column(Date, nullable=True)


class Investigation(Base):
    __tablename__ = "investigations"
    investigation_id: Mapped[str] = mapped_column(String(20), primary_key=True)
    case_id: Mapped[str | None] = mapped_column(String(30), nullable=True)
    provider_id: Mapped[str | None] = mapped_column(String(20), index=True, nullable=True)
    claim_id: Mapped[str | None] = mapped_column(String(20), nullable=True)
    opened_date: Mapped[date | None] = mapped_column(Date, nullable=True)
    status: Mapped[str | None] = mapped_column(String(20), nullable=True)
    outcome: Mapped[str | None] = mapped_column(String(60), nullable=True)
    severity: Mapped[str | None] = mapped_column(String(20), nullable=True)
    investigator_notes: Mapped[str | None] = mapped_column(Text, nullable=True)


# ------------------------------------------------------------- analysis output
class Case(Base):
    __tablename__ = "cases"
    case_id: Mapped[str] = mapped_column(String(30), primary_key=True)
    entity_type: Mapped[str] = mapped_column(String(20))          # PROVIDER | NETWORK
    entity_id: Mapped[str] = mapped_column(String(40), index=True)
    entity_name: Mapped[str | None] = mapped_column(String(160), nullable=True)
    risk_score: Mapped[float] = mapped_column(Float)
    priority_score: Mapped[float] = mapped_column(Float, index=True)
    potential_exposure: Mapped[float] = mapped_column(Float)
    member_impact: Mapped[int] = mapped_column(Integer)
    severity: Mapped[str] = mapped_column(String(20))             # CRITICAL | HIGH | MEDIUM | LOW
    evidence_strength: Mapped[str] = mapped_column(String(10))    # HIGH | MEDIUM | LOW
    confidence: Mapped[str] = mapped_column(String(10))
    status: Mapped[str] = mapped_column(String(30), default="NEW")
    recommendation: Mapped[str] = mapped_column(String(60))
    recommendation_reason: Mapped[str | None] = mapped_column(Text, nullable=True)
    future_risk_30: Mapped[float] = mapped_column(Float, default=0)
    future_risk_60: Mapped[float] = mapped_column(Float, default=0)
    future_risk_90: Mapped[float] = mapped_column(Float, default=0)
    rule_risk: Mapped[float] = mapped_column(Float, default=0)
    ml_risk: Mapped[float] = mapped_column(Float, default=0)
    graph_risk: Mapped[float] = mapped_column(Float, default=0)
    historical_risk: Mapped[float] = mapped_column(Float, default=0)
    categories: Mapped[list] = mapped_column(JSON, default=list)
    provider_ids: Mapped[list] = mapped_column(JSON, default=list)
    network_id: Mapped[str | None] = mapped_column(String(30), nullable=True)
    specialty: Mapped[str | None] = mapped_column(String(60), nullable=True)
    location: Mapped[str | None] = mapped_column(String(20), nullable=True)
    facility_id: Mapped[str | None] = mapped_column(String(20), nullable=True)
    recommended_this_week: Mapped[bool] = mapped_column(Boolean, default=False)
    assigned_to: Mapped[str | None] = mapped_column(String(60), nullable=True)
    closure_outcome: Mapped[str | None] = mapped_column(String(60), nullable=True)
    first_signal_date: Mapped[date | None] = mapped_column(Date, nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=datetime.utcnow)
    updated_at: Mapped[datetime] = mapped_column(DateTime, default=datetime.utcnow, onupdate=datetime.utcnow)

    evidence: Mapped[list[Evidence]] = relationship(back_populates="case", cascade="all, delete-orphan")
    timeline: Mapped[list[CaseTimeline]] = relationship(back_populates="case", cascade="all, delete-orphan")


class Evidence(Base):
    __tablename__ = "evidence"
    evidence_id: Mapped[str] = mapped_column(String(40), primary_key=True)
    case_id: Mapped[str] = mapped_column(ForeignKey("cases.case_id", ondelete="CASCADE"), index=True)
    evidence_type: Mapped[str] = mapped_column(String(40))
    method: Mapped[str] = mapped_column(String(20))               # RULE | ML | GRAPH | HISTORY | PREDICTION
    title: Mapped[str] = mapped_column(String(200))
    description: Mapped[str] = mapped_column(Text)
    source_table: Mapped[str] = mapped_column(String(40))
    source_ids: Mapped[list] = mapped_column(JSON, default=list)
    source_fields: Mapped[list] = mapped_column(JSON, default=list)
    metrics: Mapped[dict] = mapped_column(JSON, default=dict)
    severity: Mapped[str] = mapped_column(String(20))
    strength: Mapped[float] = mapped_column(Float)                # 0-1
    provider_id: Mapped[str | None] = mapped_column(String(20), nullable=True)

    case: Mapped[Case] = relationship(back_populates="evidence")


class CaseTimeline(Base):
    __tablename__ = "case_timeline"
    timeline_id: Mapped[str] = mapped_column(String(40), primary_key=True)
    case_id: Mapped[str] = mapped_column(ForeignKey("cases.case_id", ondelete="CASCADE"), index=True)
    event_date: Mapped[date] = mapped_column(Date)
    event_type: Mapped[str] = mapped_column(String(40))
    description: Mapped[str] = mapped_column(Text)
    source_id: Mapped[str | None] = mapped_column(String(40), nullable=True)
    source_table: Mapped[str | None] = mapped_column(String(40), nullable=True)

    case: Mapped[Case] = relationship(back_populates="timeline")


class AuditLog(Base):
    __tablename__ = "audit_logs"
    log_id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    case_id: Mapped[str | None] = mapped_column(String(30), index=True, nullable=True)
    user_id: Mapped[str] = mapped_column(String(60))
    action: Mapped[str] = mapped_column(String(40))
    timestamp: Mapped[datetime] = mapped_column(DateTime, default=datetime.utcnow, index=True)
    notes: Mapped[str | None] = mapped_column(Text, nullable=True)
    details: Mapped[dict] = mapped_column(JSON, default=dict)


class InvestigationBrief(Base):
    __tablename__ = "investigation_briefs"
    brief_id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    case_id: Mapped[str] = mapped_column(String(30), index=True)
    generator: Mapped[str] = mapped_column(String(40))            # llm:<model> | template
    content: Mapped[dict] = mapped_column(JSON)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=datetime.utcnow)
    created_by: Mapped[str] = mapped_column(String(60), default="system")


class ProviderScore(Base):
    __tablename__ = "provider_scores"
    provider_id: Mapped[str] = mapped_column(String(20), primary_key=True)
    specialty: Mapped[str | None] = mapped_column(String(60), nullable=True)
    rule_risk: Mapped[float] = mapped_column(Float)
    ml_risk: Mapped[float] = mapped_column(Float)
    graph_risk: Mapped[float] = mapped_column(Float)
    historical_risk: Mapped[float] = mapped_column(Float)
    final_risk: Mapped[float] = mapped_column(Float, index=True)
    future_risk_30: Mapped[float] = mapped_column(Float)
    future_risk_60: Mapped[float] = mapped_column(Float)
    future_risk_90: Mapped[float] = mapped_column(Float)
    evidence_strength: Mapped[str] = mapped_column(String(10))
    triggered_rules: Mapped[list] = mapped_column(JSON, default=list)
    features: Mapped[dict] = mapped_column(JSON, default=dict)
    ml_explanation: Mapped[list] = mapped_column(JSON, default=list)
    network_id: Mapped[str | None] = mapped_column(String(30), nullable=True)
    exposure: Mapped[float] = mapped_column(Float, default=0)
    member_impact: Mapped[int] = mapped_column(Integer, default=0)


class ClaimFlag(Base):
    __tablename__ = "claim_flags"
    flag_id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    claim_id: Mapped[str] = mapped_column(String(20), index=True)
    provider_id: Mapped[str] = mapped_column(String(20), index=True)
    rule: Mapped[str] = mapped_column(String(40), index=True)
    detail: Mapped[str] = mapped_column(Text)
    amount_at_risk: Mapped[float] = mapped_column(Float, default=0)
    service_date: Mapped[date | None] = mapped_column(Date, nullable=True)


class Network(Base):
    __tablename__ = "networks"
    network_id: Mapped[str] = mapped_column(String(30), primary_key=True)
    risk_score: Mapped[float] = mapped_column(Float)
    provider_ids: Mapped[list] = mapped_column(JSON)
    facility_ids: Mapped[list] = mapped_column(JSON)
    ownership_groups: Mapped[list] = mapped_column(JSON)
    member_count: Mapped[int] = mapped_column(Integer)
    claim_count: Mapped[int] = mapped_column(Integer)
    total_billed: Mapped[float] = mapped_column(Float)
    density: Mapped[float] = mapped_column(Float)
    signals: Mapped[list] = mapped_column(JSON, default=list)
    summary: Mapped[str] = mapped_column(Text)


class AnalysisRun(Base):
    __tablename__ = "analysis_runs"
    run_id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    started_at: Mapped[datetime] = mapped_column(DateTime, default=datetime.utcnow)
    finished_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)
    status: Mapped[str] = mapped_column(String(20), default="RUNNING")
    dataset: Mapped[str] = mapped_column(String(40), default="demo")
    as_of_date: Mapped[date | None] = mapped_column(Date, nullable=True)
    summary: Mapped[dict] = mapped_column(JSON, default=dict)   # funnel, dashboard aggregates, metrics
    error: Mapped[str | None] = mapped_column(Text, nullable=True)


class GroundTruthProvider(Base):
    __tablename__ = "ground_truth_providers"
    provider_id: Mapped[str] = mapped_column(String(20), primary_key=True)
    suspicious_label: Mapped[int] = mapped_column(Integer)
    scenarios: Mapped[str | None] = mapped_column(Text, nullable=True)
    network_id: Mapped[str | None] = mapped_column(String(30), nullable=True)
    borderline: Mapped[bool] = mapped_column(Boolean, default=False)


class GroundTruthClaim(Base):
    __tablename__ = "ground_truth_claims"
    claim_id: Mapped[str] = mapped_column(String(20), primary_key=True)
    injected_scenario: Mapped[str] = mapped_column(String(40))


# ------------------------------------------------------- investigator workspace
# Used by the Investigator PWA. Not analysis output: these survive re-analysis (like audit_logs).
class Investigator(Base):
    """SIU investigators. `name` is what the admin app stores in cases.assigned_to."""
    __tablename__ = "investigators"
    investigator_id: Mapped[str] = mapped_column(String(40), primary_key=True)
    name: Mapped[str] = mapped_column(String(60), unique=True)
    title: Mapped[str | None] = mapped_column(String(80), nullable=True)
    password_hash: Mapped[str] = mapped_column(String(200))
    active: Mapped[bool] = mapped_column(Boolean, default=True)
    # Set for self-registered accounts (sign-in by email). Added to existing databases by ensure_investigator_schema().
    email: Mapped[str | None] = mapped_column(String(254), nullable=True)


class EvidenceReview(Base):
    """An investigator's verdict on one system-generated evidence item (the evidence checklist)."""
    __tablename__ = "evidence_reviews"
    review_id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    case_id: Mapped[str] = mapped_column(String(30), index=True)
    evidence_id: Mapped[str] = mapped_column(String(40), index=True)
    verdict: Mapped[str] = mapped_column(String(20))              # CONFIRMED | DISPUTED | NEEDS_RECORDS
    note: Mapped[str | None] = mapped_column(Text, nullable=True)
    reviewed_by: Mapped[str] = mapped_column(String(60))
    reviewed_at: Mapped[datetime] = mapped_column(DateTime, default=datetime.utcnow)


class CustomRuleRecord(Base):
    """Admin-defined detection rule, evaluated by the rule engine alongside the built-in rules (ml.rules.engine.CustomRule).
    Configuration, not analysis output: survives re-analysis."""
    __tablename__ = "custom_rules"
    rule_id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    rule_key: Mapped[str] = mapped_column(String(60), unique=True)      # evidence/flag identifier, fixed at creation
    name: Mapped[str] = mapped_column(String(60))
    description: Mapped[str] = mapped_column(Text)
    conditions: Mapped[list] = mapped_column(JSON)
    min_claims: Mapped[int] = mapped_column(Integer, default=3)
    min_share: Mapped[float] = mapped_column(Float, default=0.0)
    weight: Mapped[float] = mapped_column(Float)
    active: Mapped[bool] = mapped_column(Boolean, default=True)
    created_by: Mapped[str] = mapped_column(String(60))
    created_at: Mapped[datetime] = mapped_column(DateTime, default=datetime.utcnow)
    updated_at: Mapped[datetime] = mapped_column(DateTime, default=datetime.utcnow)


class ReopenRequest(Base):
    """An investigator's request to reopen a closed case; an administrator approves or rejects it.
    Survives re-analysis. Reopening changes the case status only - no case history is removed."""
    __tablename__ = "reopen_requests"
    request_id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    case_id: Mapped[str] = mapped_column(String(30), index=True)
    requested_by: Mapped[str] = mapped_column(String(60))          # investigator name (as in cases.assigned_to)
    reason: Mapped[str] = mapped_column(Text)
    status: Mapped[str] = mapped_column(String(20), default="PENDING")   # PENDING | APPROVED | REJECTED
    requested_at: Mapped[datetime] = mapped_column(DateTime, default=datetime.utcnow)
    decided_by: Mapped[str | None] = mapped_column(String(60), nullable=True)
    decided_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)
    decision_note: Mapped[str | None] = mapped_column(Text, nullable=True)


class CaseFinding(Base):
    """A documented investigation finding, optionally tied to evidence items or claims."""
    __tablename__ = "case_findings"
    finding_id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    case_id: Mapped[str] = mapped_column(String(30), index=True)
    category: Mapped[str] = mapped_column(String(40))
    summary: Mapped[str] = mapped_column(Text)
    evidence_ids: Mapped[list] = mapped_column(JSON, default=list)
    claim_ids: Mapped[list] = mapped_column(JSON, default=list)
    created_by: Mapped[str] = mapped_column(String(60))
    created_at: Mapped[datetime] = mapped_column(DateTime, default=datetime.utcnow)
