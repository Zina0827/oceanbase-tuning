-- Week5 B1/B2/B4 engineering integration schema.
-- Target: OceanBase MySQL mode.

CREATE DATABASE IF NOT EXISTS ob_tuning_week5;
USE ob_tuning_week5;

CREATE TABLE IF NOT EXISTS ob_tuning_parameter_boundary (
  experiment_id VARCHAR(64) NOT NULL,
  parameter_name VARCHAR(256) NOT NULL,
  category VARCHAR(64),
  action_type VARCHAR(32),
  current_value VARCHAR(256),
  hard_min VARCHAR(128),
  hard_max VARCHAR(128),
  safe_min VARCHAR(128),
  safe_max VARCHAR(128),
  step VARCHAR(128),
  enum_values VARCHAR(512),
  risk_level VARCHAR(32),
  can_modify VARCHAR(32),
  auto_execute_allowed TINYINT DEFAULT 0,
  requires_approval TINYINT DEFAULT 1,
  rollback_value VARCHAR(256),
  constraint_reason VARCHAR(512),
  updated_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP ON UPDATE CURRENT_TIMESTAMP,
  PRIMARY KEY (experiment_id, parameter_name)
);

CREATE TABLE IF NOT EXISTS ob_tuning_trial_plan (
  trial_id VARCHAR(64) NOT NULL PRIMARY KEY,
  experiment_id VARCHAR(64) NOT NULL,
  round_id INT NOT NULL,
  workload_type VARCHAR(32) NOT NULL,
  workload_name VARCHAR(128) NOT NULL,
  parameter_name VARCHAR(256) NOT NULL,
  old_value VARCHAR(256),
  new_value VARCHAR(256),
  safe_min VARCHAR(128),
  safe_max VARCHAR(128),
  step VARCHAR(128),
  risk_level VARCHAR(32),
  requires_approval TINYINT DEFAULT 1,
  rollback_value VARCHAR(256),
  status VARCHAR(32) DEFAULT 'planned',
  execution_owner VARCHAR(32) DEFAULT 'B4',
  notes VARCHAR(1024),
  created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
  updated_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP ON UPDATE CURRENT_TIMESTAMP,
  KEY idx_trial_status (status),
  KEY idx_trial_workload (workload_type),
  KEY idx_trial_parameter (parameter_name)
);

CREATE TABLE IF NOT EXISTS ob_tuning_validation_feedback (
  feedback_id BIGINT NOT NULL AUTO_INCREMENT PRIMARY KEY,
  trial_id VARCHAR(64) NOT NULL,
  experiment_id VARCHAR(64) NOT NULL,
  round_id INT NOT NULL,
  workload_type VARCHAR(32) NOT NULL,
  parameter_name VARCHAR(256) NOT NULL,
  old_value VARCHAR(256),
  new_value VARCHAR(256),
  before_throughput DOUBLE,
  after_throughput DOUBLE,
  before_avg_latency_ms DOUBLE,
  after_avg_latency_ms DOUBLE,
  before_p95_latency_ms DOUBLE,
  after_p95_latency_ms DOUBLE,
  before_p99_latency_ms DOUBLE,
  after_p99_latency_ms DOUBLE,
  before_error_count INT DEFAULT 0,
  after_error_count INT DEFAULT 0,
  reward DOUBLE,
  status VARCHAR(32),
  rollback_status VARCHAR(32),
  started_at VARCHAR(64),
  ended_at VARCHAR(64),
  source VARCHAR(64) DEFAULT 'B4',
  created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
  KEY idx_feedback_trial (trial_id),
  KEY idx_feedback_parameter (parameter_name),
  KEY idx_feedback_workload (workload_type)
);

CREATE TABLE IF NOT EXISTS ob_tuning_event_outbox (
  event_id VARCHAR(128) NOT NULL PRIMARY KEY,
  event_type VARCHAR(64) NOT NULL,
  aggregate_id VARCHAR(128) NOT NULL,
  target_module VARCHAR(32) NOT NULL,
  payload_json TEXT NOT NULL,
  status VARCHAR(32) DEFAULT 'pending',
  created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
  published_at TIMESTAMP NULL,
  KEY idx_event_status (status),
  KEY idx_event_target (target_module)
);
