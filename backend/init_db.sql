-- AIJobMate V3.1 数据库结构
-- 由 `python -m app.data.dump_schema` 从 SQLAlchemy 模型生成，请勿手改。
-- 表数：19

SET NAMES utf8mb4;
SET FOREIGN_KEY_CHECKS = 0;

-- ---- requirements
CREATE TABLE requirements (
	id BIGINT NOT NULL AUTO_INCREMENT, 
	job_snapshot_id BIGINT NOT NULL, 
	req_code VARCHAR(50) NOT NULL, 
	text TEXT, 
	capability VARCHAR(200), 
	capability_tag_id BIGINT, 
	family_id VARCHAR(50), 
	level ENUM('must','core','nice','plus') NOT NULL, 
	weight_raw JSON, 
	weight DOUBLE, 
	rubric JSON, 
	substitutes JSON, 
	signals JSON, 
	gate_rule JSON, 
	source_span JSON, 
	conflict INTEGER, 
	created_at DATETIME DEFAULT now(), 
	PRIMARY KEY (id), 
	FOREIGN KEY(job_snapshot_id) REFERENCES job_snapshots (id), 
	FOREIGN KEY(capability_tag_id) REFERENCES standard_ability_tags (id)
)

CREATE INDEX ix_req_snapshot_code ON requirements (job_snapshot_id, req_code)

CREATE INDEX ix_requirements_family_id ON requirements (family_id)

CREATE INDEX ix_requirements_job_snapshot_id ON requirements (job_snapshot_id)

-- ---- evidence
CREATE TABLE evidence (
	id BIGINT NOT NULL AUTO_INCREMENT, 
	resume_snapshot_id BIGINT NOT NULL, 
	ev_code VARCHAR(50) NOT NULL, 
	source VARCHAR(50), 
	time_range JSON, 
	`role` ENUM('主导','参与','旁观'), 
	action TEXT, 
	tech TEXT, 
	scale JSON, 
	result_quant TEXT, 
	raw_quote TEXT, 
	span JSON, 
	confidence ENUM('high','medium','low'), 
	verified INTEGER, 
	signals JSON, 
	created_at DATETIME DEFAULT now(), 
	PRIMARY KEY (id), 
	FOREIGN KEY(resume_snapshot_id) REFERENCES resume_snapshots (id)
)

CREATE INDEX ix_ev_snapshot_code ON evidence (resume_snapshot_id, ev_code)

CREATE INDEX ix_evidence_resume_snapshot_id ON evidence (resume_snapshot_id)

-- ---- judgements
CREATE TABLE judgements (
	id BIGINT NOT NULL AUTO_INCREMENT, 
	requirement_id BIGINT NOT NULL, 
	state ENUM('满足','部分满足','简历未证明') NOT NULL, 
	score INTEGER, 
	cited_ev JSON, 
	reason TEXT, 
	missing TEXT, 
	search_trace JSON, 
	gate_state ENUM('通过','不通过','未提及'), 
	gate_reason TEXT, 
	model_ver VARCHAR(100), 
	prompt_ver VARCHAR(100), 
	sample_round INTEGER, 
	created_at DATETIME DEFAULT now(), 
	PRIMARY KEY (id), 
	FOREIGN KEY(requirement_id) REFERENCES requirements (id)
)

CREATE INDEX ix_jdg_req_round ON judgements (requirement_id, sample_round)

CREATE INDEX ix_judgements_requirement_id ON judgements (requirement_id)

-- ---- report_snapshots
CREATE TABLE report_snapshots (
	id BIGINT NOT NULL AUTO_INCREMENT, 
	user_id BIGINT NOT NULL, 
	job_snapshot_id BIGINT, 
	resume_snapshot_id BIGINT, 
	jd_hash VARCHAR(64) NOT NULL, 
	resume_hash VARCHAR(64) NOT NULL, 
	weight_profile JSON, 
	config_version VARCHAR(50), 
	requirement_set_hash VARCHAR(64), 
	score DOUBLE, 
	coverage DOUBLE, 
	band VARCHAR(50), 
	stability JSON, 
	high_cost INTEGER, 
	degraded INTEGER, 
	version VARCHAR(20), 
	llm_calls INTEGER, 
	notes JSON, 
	stage_timings JSON, 
	created_at DATETIME DEFAULT now(), 
	PRIMARY KEY (id), 
	FOREIGN KEY(user_id) REFERENCES users (id), 
	FOREIGN KEY(job_snapshot_id) REFERENCES job_snapshots (id), 
	FOREIGN KEY(resume_snapshot_id) REFERENCES resume_snapshots (id)
)

CREATE INDEX ix_report_snapshots_jd_hash ON report_snapshots (jd_hash)

CREATE INDEX ix_report_snapshots_resume_hash ON report_snapshots (resume_hash)

CREATE INDEX ix_report_snapshots_user_id ON report_snapshots (user_id)

CREATE INDEX ix_rpt_user_jd ON report_snapshots (user_id, jd_hash)

-- ---- weight_profiles
CREATE TABLE weight_profiles (
	id BIGINT NOT NULL AUTO_INCREMENT, 
	jd_hash VARCHAR(64) NOT NULL, 
	requirement_set_hash VARCHAR(64), 
	weight_profile JSON, 
	alpha_used DOUBLE, 
	prior_version VARCHAR(50), 
	config_version VARCHAR(50), 
	created_at DATETIME DEFAULT now(), 
	PRIMARY KEY (id)
)

CREATE INDEX ix_weight_profiles_jd_hash ON weight_profiles (jd_hash)

CREATE UNIQUE INDEX ux_weight_jd_hash ON weight_profiles (jd_hash)

-- ---- user_weight_adjusts
CREATE TABLE user_weight_adjusts (
	id BIGINT NOT NULL AUTO_INCREMENT, 
	user_id BIGINT NOT NULL, 
	jd_hash VARCHAR(64) NOT NULL, 
	req_code VARCHAR(50) NOT NULL, 
	coefficient DOUBLE, 
	created_at DATETIME DEFAULT now(), 
	PRIMARY KEY (id), 
	FOREIGN KEY(user_id) REFERENCES users (id)
)

CREATE INDEX ix_user_weight_adjusts_jd_hash ON user_weight_adjusts (jd_hash)

CREATE INDEX ix_user_weight_adjusts_user_id ON user_weight_adjusts (user_id)

CREATE UNIQUE INDEX ux_adjust_user_jd_req ON user_weight_adjusts (user_id, jd_hash, req_code)

-- ---- feedbacks
CREATE TABLE feedbacks (
	id BIGINT NOT NULL AUTO_INCREMENT, 
	judgement_id BIGINT NOT NULL, 
	user_id BIGINT NOT NULL, 
	type VARCHAR(50), 
	user_note TEXT, 
	status ENUM('待复核','已采纳','已驳回'), 
	reviewer VARCHAR(50), 
	created_at DATETIME DEFAULT now(), 
	PRIMARY KEY (id), 
	FOREIGN KEY(judgement_id) REFERENCES judgements (id), 
	FOREIGN KEY(user_id) REFERENCES users (id)
)

CREATE INDEX ix_feedbacks_judgement_id ON feedbacks (judgement_id)

CREATE INDEX ix_feedbacks_user_id ON feedbacks (user_id)

-- ---- llm_extraction_cache
CREATE TABLE llm_extraction_cache (
	id BIGINT NOT NULL AUTO_INCREMENT, 
	user_id BIGINT NOT NULL, 
	content_hash VARCHAR(64) NOT NULL, 
	content_type ENUM('jd','resume') NOT NULL, 
	stage VARCHAR(50) NOT NULL, 
	extracted_tags TEXT NOT NULL, 
	created_at DATETIME DEFAULT now(), 
	PRIMARY KEY (id), 
	CONSTRAINT uk_user_content_stage UNIQUE (user_id, content_hash, content_type, stage)
)

CREATE INDEX ix_llm_extraction_cache_user_id ON llm_extraction_cache (user_id)

-- ---- model_input_cache
CREATE TABLE model_input_cache (
	id BIGINT NOT NULL AUTO_INCREMENT, 
	kind VARCHAR(24) NOT NULL, 
	content_hash VARCHAR(64) NOT NULL, 
	payload JSON NOT NULL, 
	created_at DATETIME DEFAULT now(), 
	PRIMARY KEY (id), 
	CONSTRAINT uk_model_input_cache UNIQUE (kind, content_hash)
)

-- ---- jobs
CREATE TABLE jobs (
	id BIGINT NOT NULL AUTO_INCREMENT, 
	user_id BIGINT NOT NULL, 
	company_name VARCHAR(100), 
	job_name VARCHAR(100), 
	content TEXT, 
	remark VARCHAR(500), 
	is_deleted BIGINT, 
	created_at DATETIME DEFAULT now(), 
	updated_at DATETIME DEFAULT now(), 
	PRIMARY KEY (id), 
	FOREIGN KEY(user_id) REFERENCES users (id)
)

CREATE INDEX ix_jobs_user_id ON jobs (user_id)

-- ---- resumes
CREATE TABLE resumes (
	id BIGINT NOT NULL AUTO_INCREMENT, 
	user_id BIGINT NOT NULL, 
	name VARCHAR(100), 
	content TEXT, 
	remark VARCHAR(500), 
	is_deleted BIGINT, 
	created_at DATETIME DEFAULT now(), 
	updated_at DATETIME DEFAULT now(), 
	PRIMARY KEY (id), 
	FOREIGN KEY(user_id) REFERENCES users (id)
)

CREATE INDEX ix_resumes_user_id ON resumes (user_id)

-- ---- job_snapshots
CREATE TABLE job_snapshots (
	id BIGINT NOT NULL AUTO_INCREMENT, 
	user_id BIGINT NOT NULL, 
	report_id BIGINT, 
	job_name VARCHAR(200), 
	company_name VARCHAR(200), 
	content TEXT, 
	jd_hash VARCHAR(64), 
	created_at DATETIME DEFAULT now(), 
	PRIMARY KEY (id), 
	FOREIGN KEY(user_id) REFERENCES users (id)
)

CREATE INDEX ix_job_snapshots_jd_hash ON job_snapshots (jd_hash)

CREATE INDEX ix_job_snapshots_report_id ON job_snapshots (report_id)

CREATE INDEX ix_job_snapshots_user_id ON job_snapshots (user_id)

-- ---- resume_snapshots
CREATE TABLE resume_snapshots (
	id BIGINT NOT NULL AUTO_INCREMENT, 
	user_id BIGINT NOT NULL, 
	report_id BIGINT, 
	name VARCHAR(200), 
	content TEXT, 
	resume_hash VARCHAR(64), 
	created_at DATETIME DEFAULT now(), 
	PRIMARY KEY (id), 
	FOREIGN KEY(user_id) REFERENCES users (id)
)

CREATE INDEX ix_resume_snapshots_report_id ON resume_snapshots (report_id)

CREATE INDEX ix_resume_snapshots_resume_hash ON resume_snapshots (resume_hash)

CREATE INDEX ix_resume_snapshots_user_id ON resume_snapshots (user_id)

-- ---- standard_ability_tags
CREATE TABLE standard_ability_tags (
	id BIGINT NOT NULL AUTO_INCREMENT, 
	level1_category VARCHAR(50), 
	level2_domain VARCHAR(50), 
	family_id VARCHAR(50), 
	standard_name VARCHAR(100), 
	tag_desc VARCHAR(500), 
	canonical_id BIGINT, 
	required_signals TEXT, 
	negative_signals TEXT, 
	default_priority ENUM('core','secondary'), 
	enable BIGINT, 
	created_at DATETIME DEFAULT now(), 
	PRIMARY KEY (id)
)

CREATE INDEX ix_standard_ability_tags_canonical_id ON standard_ability_tags (canonical_id)

CREATE INDEX ix_standard_ability_tags_family_id ON standard_ability_tags (family_id)

CREATE INDEX ix_standard_ability_tags_standard_name ON standard_ability_tags (standard_name)

CREATE INDEX ix_tag_family_name ON standard_ability_tags (family_id, standard_name)

-- ---- tag_synonyms
CREATE TABLE tag_synonyms (
	id BIGINT NOT NULL AUTO_INCREMENT, 
	tag_id BIGINT NOT NULL, 
	synonym VARCHAR(100) NOT NULL, 
	created_at DATETIME DEFAULT now(), 
	PRIMARY KEY (id), 
	FOREIGN KEY(tag_id) REFERENCES standard_ability_tags (id)
)

CREATE INDEX ix_synonym_lower ON tag_synonyms (synonym, tag_id)

CREATE INDEX ix_tag_synonyms_synonym ON tag_synonyms (synonym)

CREATE INDEX ix_tag_synonyms_tag_id ON tag_synonyms (tag_id)

-- ---- tag_candidate_pool
CREATE TABLE tag_candidate_pool (
	id BIGINT NOT NULL AUTO_INCREMENT, 
	tag_name VARCHAR(100), 
	tag_desc VARCHAR(500), 
	category VARCHAR(50), 
	source_type ENUM('jd','resume'), 
	source_id BIGINT, 
	status ENUM('pending','approved','rejected'), 
	created_at DATETIME DEFAULT now(), 
	PRIMARY KEY (id)
)

CREATE INDEX ix_tag_candidate_pool_tag_name ON tag_candidate_pool (tag_name)

-- ---- standard_tag_embeddings
CREATE TABLE standard_tag_embeddings (
	id BIGINT NOT NULL AUTO_INCREMENT, 
	tag_id BIGINT NOT NULL, 
	model VARCHAR(100) NOT NULL, 
	dim INTEGER NOT NULL, 
	vector TEXT NOT NULL, 
	updated_at DATETIME DEFAULT now(), 
	PRIMARY KEY (id), 
	FOREIGN KEY(tag_id) REFERENCES standard_ability_tags (id)
)

CREATE INDEX ix_standard_tag_embeddings_tag_id ON standard_tag_embeddings (tag_id)

CREATE UNIQUE INDEX ux_tag_emb_model ON standard_tag_embeddings (tag_id, model)

-- ---- system_config
CREATE TABLE system_config (
	id BIGINT NOT NULL AUTO_INCREMENT, 
	key_name VARCHAR(50), 
	value TEXT, 
	updated_at DATETIME DEFAULT now(), 
	PRIMARY KEY (id), 
	UNIQUE (key_name)
)

-- ---- users
CREATE TABLE users (
	id BIGINT NOT NULL AUTO_INCREMENT, 
	username VARCHAR(50) NOT NULL, 
	password_hash VARCHAR(255) NOT NULL, 
	`role` ENUM('admin','user'), 
	created_at DATETIME DEFAULT now(), 
	updated_at DATETIME DEFAULT now(), 
	PRIMARY KEY (id)
)

CREATE UNIQUE INDEX ix_users_username ON users (username)

SET FOREIGN_KEY_CHECKS = 1;
