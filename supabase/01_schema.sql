-- ClaimShield Nexus schema for Supabase PostgreSQL.
-- Generated from backend/app/models/tables.py (the same models the FastAPI backend uses).
-- Safe to run more than once: only creates what is missing; never drops or alters existing tables.

CREATE TABLE IF NOT EXISTS analysis_runs (
	run_id SERIAL NOT NULL, 
	started_at TIMESTAMP WITHOUT TIME ZONE NOT NULL, 
	finished_at TIMESTAMP WITHOUT TIME ZONE, 
	status VARCHAR(20) NOT NULL, 
	dataset VARCHAR(40) NOT NULL, 
	as_of_date DATE, 
	summary JSON NOT NULL, 
	error TEXT, 
	PRIMARY KEY (run_id)
);


CREATE TABLE IF NOT EXISTS audit_logs (
	log_id SERIAL NOT NULL, 
	case_id VARCHAR(30), 
	user_id VARCHAR(60) NOT NULL, 
	action VARCHAR(40) NOT NULL, 
	timestamp TIMESTAMP WITHOUT TIME ZONE NOT NULL, 
	notes TEXT, 
	details JSON NOT NULL, 
	PRIMARY KEY (log_id)
);

CREATE INDEX IF NOT EXISTS ix_audit_logs_case_id ON audit_logs (case_id);
CREATE INDEX IF NOT EXISTS ix_audit_logs_timestamp ON audit_logs (timestamp);

CREATE TABLE IF NOT EXISTS case_findings (
	finding_id SERIAL NOT NULL, 
	case_id VARCHAR(30) NOT NULL, 
	category VARCHAR(40) NOT NULL, 
	summary TEXT NOT NULL, 
	evidence_ids JSON NOT NULL, 
	claim_ids JSON NOT NULL, 
	created_by VARCHAR(60) NOT NULL, 
	created_at TIMESTAMP WITHOUT TIME ZONE NOT NULL, 
	PRIMARY KEY (finding_id)
);

CREATE INDEX IF NOT EXISTS ix_case_findings_case_id ON case_findings (case_id);

CREATE TABLE IF NOT EXISTS cases (
	case_id VARCHAR(30) NOT NULL, 
	entity_type VARCHAR(20) NOT NULL, 
	entity_id VARCHAR(40) NOT NULL, 
	entity_name VARCHAR(160), 
	risk_score FLOAT NOT NULL, 
	priority_score FLOAT NOT NULL, 
	potential_exposure FLOAT NOT NULL, 
	member_impact INTEGER NOT NULL, 
	severity VARCHAR(20) NOT NULL, 
	evidence_strength VARCHAR(10) NOT NULL, 
	confidence VARCHAR(10) NOT NULL, 
	status VARCHAR(30) NOT NULL, 
	recommendation VARCHAR(60) NOT NULL, 
	recommendation_reason TEXT, 
	future_risk_30 FLOAT NOT NULL, 
	future_risk_60 FLOAT NOT NULL, 
	future_risk_90 FLOAT NOT NULL, 
	rule_risk FLOAT NOT NULL, 
	ml_risk FLOAT NOT NULL, 
	graph_risk FLOAT NOT NULL, 
	historical_risk FLOAT NOT NULL, 
	categories JSON NOT NULL, 
	provider_ids JSON NOT NULL, 
	network_id VARCHAR(30), 
	specialty VARCHAR(60), 
	location VARCHAR(20), 
	facility_id VARCHAR(20), 
	recommended_this_week BOOLEAN NOT NULL, 
	assigned_to VARCHAR(60), 
	closure_outcome VARCHAR(60), 
	first_signal_date DATE, 
	created_at TIMESTAMP WITHOUT TIME ZONE NOT NULL, 
	updated_at TIMESTAMP WITHOUT TIME ZONE NOT NULL, 
	PRIMARY KEY (case_id)
);

CREATE INDEX IF NOT EXISTS ix_cases_entity_id ON cases (entity_id);
CREATE INDEX IF NOT EXISTS ix_cases_priority_score ON cases (priority_score);

CREATE TABLE IF NOT EXISTS claim_flags (
	flag_id SERIAL NOT NULL, 
	claim_id VARCHAR(20) NOT NULL, 
	provider_id VARCHAR(20) NOT NULL, 
	rule VARCHAR(40) NOT NULL, 
	detail TEXT NOT NULL, 
	amount_at_risk FLOAT NOT NULL, 
	service_date DATE, 
	PRIMARY KEY (flag_id)
);

CREATE INDEX IF NOT EXISTS ix_claim_flags_claim_id ON claim_flags (claim_id);
CREATE INDEX IF NOT EXISTS ix_claim_flags_provider_id ON claim_flags (provider_id);
CREATE INDEX IF NOT EXISTS ix_claim_flags_rule ON claim_flags (rule);

CREATE TABLE IF NOT EXISTS claims (
	claim_id VARCHAR(20) NOT NULL, 
	member_id VARCHAR(20) NOT NULL, 
	provider_id VARCHAR(20) NOT NULL, 
	facility_id VARCHAR(20), 
	service_date DATE NOT NULL, 
	submission_date DATE, 
	procedure_code VARCHAR(20) NOT NULL, 
	diagnosis_code VARCHAR(20), 
	claim_amount FLOAT NOT NULL, 
	quantity INTEGER NOT NULL, 
	place_of_service VARCHAR(40), 
	referral_provider_id VARCHAR(20), 
	status VARCHAR(20) NOT NULL, 
	PRIMARY KEY (claim_id)
);

CREATE INDEX IF NOT EXISTS ix_claims_facility_id ON claims (facility_id);
CREATE INDEX IF NOT EXISTS ix_claims_member_id ON claims (member_id);
CREATE INDEX IF NOT EXISTS ix_claims_provider_id ON claims (provider_id);
CREATE INDEX IF NOT EXISTS ix_claims_service_date ON claims (service_date);

CREATE TABLE IF NOT EXISTS custom_rules (
	rule_id SERIAL NOT NULL, 
	rule_key VARCHAR(60) NOT NULL, 
	name VARCHAR(60) NOT NULL, 
	description TEXT NOT NULL, 
	conditions JSON NOT NULL, 
	min_claims INTEGER NOT NULL, 
	min_share FLOAT NOT NULL, 
	weight FLOAT NOT NULL, 
	active BOOLEAN NOT NULL, 
	created_by VARCHAR(60) NOT NULL, 
	created_at TIMESTAMP WITHOUT TIME ZONE NOT NULL, 
	updated_at TIMESTAMP WITHOUT TIME ZONE NOT NULL, 
	PRIMARY KEY (rule_id), 
	UNIQUE (rule_key)
);


CREATE TABLE IF NOT EXISTS evidence_reviews (
	review_id SERIAL NOT NULL, 
	case_id VARCHAR(30) NOT NULL, 
	evidence_id VARCHAR(40) NOT NULL, 
	verdict VARCHAR(20) NOT NULL, 
	note TEXT, 
	reviewed_by VARCHAR(60) NOT NULL, 
	reviewed_at TIMESTAMP WITHOUT TIME ZONE NOT NULL, 
	PRIMARY KEY (review_id)
);

CREATE INDEX IF NOT EXISTS ix_evidence_reviews_case_id ON evidence_reviews (case_id);
CREATE INDEX IF NOT EXISTS ix_evidence_reviews_evidence_id ON evidence_reviews (evidence_id);

CREATE TABLE IF NOT EXISTS facilities (
	facility_id VARCHAR(20) NOT NULL, 
	name VARCHAR(120) NOT NULL, 
	facility_type VARCHAR(60), 
	location VARCHAR(20), 
	ownership_group VARCHAR(40), 
	PRIMARY KEY (facility_id)
);


CREATE TABLE IF NOT EXISTS ground_truth_claims (
	claim_id VARCHAR(20) NOT NULL, 
	injected_scenario VARCHAR(40) NOT NULL, 
	PRIMARY KEY (claim_id)
);


CREATE TABLE IF NOT EXISTS ground_truth_providers (
	provider_id VARCHAR(20) NOT NULL, 
	suspicious_label INTEGER NOT NULL, 
	scenarios TEXT, 
	network_id VARCHAR(30), 
	borderline BOOLEAN NOT NULL, 
	PRIMARY KEY (provider_id)
);


CREATE TABLE IF NOT EXISTS investigation_briefs (
	brief_id SERIAL NOT NULL, 
	case_id VARCHAR(30) NOT NULL, 
	generator VARCHAR(40) NOT NULL, 
	content JSON NOT NULL, 
	created_at TIMESTAMP WITHOUT TIME ZONE NOT NULL, 
	created_by VARCHAR(60) NOT NULL, 
	PRIMARY KEY (brief_id)
);

CREATE INDEX IF NOT EXISTS ix_investigation_briefs_case_id ON investigation_briefs (case_id);

CREATE TABLE IF NOT EXISTS investigations (
	investigation_id VARCHAR(20) NOT NULL, 
	case_id VARCHAR(30), 
	provider_id VARCHAR(20), 
	claim_id VARCHAR(20), 
	opened_date DATE, 
	status VARCHAR(20), 
	outcome VARCHAR(60), 
	severity VARCHAR(20), 
	investigator_notes TEXT, 
	PRIMARY KEY (investigation_id)
);

CREATE INDEX IF NOT EXISTS ix_investigations_provider_id ON investigations (provider_id);

CREATE TABLE IF NOT EXISTS investigators (
	investigator_id VARCHAR(40) NOT NULL, 
	name VARCHAR(60) NOT NULL, 
	title VARCHAR(80), 
	password_hash VARCHAR(200) NOT NULL, 
	active BOOLEAN NOT NULL, 
	email VARCHAR(254), 
	PRIMARY KEY (investigator_id), 
	UNIQUE (name)
);


CREATE TABLE IF NOT EXISTS locations (
	location_id VARCHAR(20) NOT NULL, 
	name VARCHAR(80) NOT NULL, 
	x_km FLOAT NOT NULL, 
	y_km FLOAT NOT NULL, 
	PRIMARY KEY (location_id)
);


CREATE TABLE IF NOT EXISTS members (
	member_id VARCHAR(20) NOT NULL, 
	age INTEGER, 
	gender VARCHAR(10), 
	location VARCHAR(20), 
	enrollment_date DATE, 
	PRIMARY KEY (member_id)
);


CREATE TABLE IF NOT EXISTS networks (
	network_id VARCHAR(30) NOT NULL, 
	risk_score FLOAT NOT NULL, 
	provider_ids JSON NOT NULL, 
	facility_ids JSON NOT NULL, 
	ownership_groups JSON NOT NULL, 
	member_count INTEGER NOT NULL, 
	claim_count INTEGER NOT NULL, 
	total_billed FLOAT NOT NULL, 
	density FLOAT NOT NULL, 
	signals JSON NOT NULL, 
	summary TEXT NOT NULL, 
	PRIMARY KEY (network_id)
);


CREATE TABLE IF NOT EXISTS provider_scores (
	provider_id VARCHAR(20) NOT NULL, 
	specialty VARCHAR(60), 
	rule_risk FLOAT NOT NULL, 
	ml_risk FLOAT NOT NULL, 
	graph_risk FLOAT NOT NULL, 
	historical_risk FLOAT NOT NULL, 
	final_risk FLOAT NOT NULL, 
	future_risk_30 FLOAT NOT NULL, 
	future_risk_60 FLOAT NOT NULL, 
	future_risk_90 FLOAT NOT NULL, 
	evidence_strength VARCHAR(10) NOT NULL, 
	triggered_rules JSON NOT NULL, 
	features JSON NOT NULL, 
	ml_explanation JSON NOT NULL, 
	network_id VARCHAR(30), 
	exposure FLOAT NOT NULL, 
	member_impact INTEGER NOT NULL, 
	PRIMARY KEY (provider_id)
);

CREATE INDEX IF NOT EXISTS ix_provider_scores_final_risk ON provider_scores (final_risk);

CREATE TABLE IF NOT EXISTS providers (
	provider_id VARCHAR(20) NOT NULL, 
	name VARCHAR(120) NOT NULL, 
	specialty VARCHAR(60) NOT NULL, 
	location VARCHAR(20), 
	facility_id VARCHAR(20), 
	ownership_group VARCHAR(40), 
	years_experience INTEGER, 
	PRIMARY KEY (provider_id)
);

CREATE INDEX IF NOT EXISTS ix_providers_specialty ON providers (specialty);

CREATE TABLE IF NOT EXISTS referrals (
	referral_id VARCHAR(20) NOT NULL, 
	member_id VARCHAR(20) NOT NULL, 
	referring_provider_id VARCHAR(20) NOT NULL, 
	receiving_provider_id VARCHAR(20) NOT NULL, 
	referral_date DATE NOT NULL, 
	PRIMARY KEY (referral_id)
);

CREATE INDEX IF NOT EXISTS ix_referrals_member_id ON referrals (member_id);
CREATE INDEX IF NOT EXISTS ix_referrals_receiving_provider_id ON referrals (receiving_provider_id);
CREATE INDEX IF NOT EXISTS ix_referrals_referring_provider_id ON referrals (referring_provider_id);

CREATE TABLE IF NOT EXISTS relationships (
	relationship_id VARCHAR(20) NOT NULL, 
	source_id VARCHAR(40) NOT NULL, 
	source_type VARCHAR(30) NOT NULL, 
	target_id VARCHAR(40) NOT NULL, 
	target_type VARCHAR(30) NOT NULL, 
	relationship_type VARCHAR(30) NOT NULL, 
	start_date DATE, 
	PRIMARY KEY (relationship_id)
);

CREATE INDEX IF NOT EXISTS ix_relationships_source_id ON relationships (source_id);
CREATE INDEX IF NOT EXISTS ix_relationships_target_id ON relationships (target_id);

CREATE TABLE IF NOT EXISTS reopen_requests (
	request_id SERIAL NOT NULL, 
	case_id VARCHAR(30) NOT NULL, 
	requested_by VARCHAR(60) NOT NULL, 
	reason TEXT NOT NULL, 
	status VARCHAR(20) NOT NULL, 
	requested_at TIMESTAMP WITHOUT TIME ZONE NOT NULL, 
	decided_by VARCHAR(60), 
	decided_at TIMESTAMP WITHOUT TIME ZONE, 
	decision_note TEXT, 
	PRIMARY KEY (request_id)
);

CREATE INDEX IF NOT EXISTS ix_reopen_requests_case_id ON reopen_requests (case_id);

CREATE TABLE IF NOT EXISTS case_timeline (
	timeline_id VARCHAR(40) NOT NULL, 
	case_id VARCHAR(30) NOT NULL, 
	event_date DATE NOT NULL, 
	event_type VARCHAR(40) NOT NULL, 
	description TEXT NOT NULL, 
	source_id VARCHAR(40), 
	source_table VARCHAR(40), 
	PRIMARY KEY (timeline_id), 
	FOREIGN KEY(case_id) REFERENCES cases (case_id) ON DELETE CASCADE
);

CREATE INDEX IF NOT EXISTS ix_case_timeline_case_id ON case_timeline (case_id);

CREATE TABLE IF NOT EXISTS evidence (
	evidence_id VARCHAR(40) NOT NULL, 
	case_id VARCHAR(30) NOT NULL, 
	evidence_type VARCHAR(40) NOT NULL, 
	method VARCHAR(20) NOT NULL, 
	title VARCHAR(200) NOT NULL, 
	description TEXT NOT NULL, 
	source_table VARCHAR(40) NOT NULL, 
	source_ids JSON NOT NULL, 
	source_fields JSON NOT NULL, 
	metrics JSON NOT NULL, 
	severity VARCHAR(20) NOT NULL, 
	strength FLOAT NOT NULL, 
	provider_id VARCHAR(20), 
	PRIMARY KEY (evidence_id), 
	FOREIGN KEY(case_id) REFERENCES cases (case_id) ON DELETE CASCADE
);

CREATE INDEX IF NOT EXISTS ix_evidence_case_id ON evidence (case_id);

-- Unique sign-in email for investigator accounts (created by the backend too; harmless if it exists)
CREATE UNIQUE INDEX IF NOT EXISTS ix_investigators_email ON investigators (email);
