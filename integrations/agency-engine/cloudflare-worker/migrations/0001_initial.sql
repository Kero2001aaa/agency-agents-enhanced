CREATE TABLE IF NOT EXISTS runs (
  run_id TEXT PRIMARY KEY,
  request_text TEXT NOT NULL,
  status TEXT NOT NULL,
  worker_slugs_json TEXT NOT NULL,
  reviewer_slugs_json TEXT NOT NULL,
  director_slug TEXT NOT NULL,
  started_at TEXT NOT NULL,
  finished_at TEXT,
  result_json TEXT,
  error_text TEXT
);

CREATE TABLE IF NOT EXISTS run_events (
  run_id TEXT NOT NULL REFERENCES runs(run_id) ON DELETE CASCADE,
  sequence INTEGER NOT NULL,
  created_at TEXT NOT NULL,
  stage TEXT NOT NULL,
  event_type TEXT NOT NULL,
  agent_slug TEXT,
  iteration INTEGER NOT NULL DEFAULT 0,
  message TEXT NOT NULL,
  data_json TEXT NOT NULL DEFAULT '{}',
  PRIMARY KEY (run_id, sequence)
);

CREATE INDEX IF NOT EXISTS idx_run_events_run_seq ON run_events(run_id, sequence);

CREATE TABLE IF NOT EXISTS ai_usage_daily (
  day_utc TEXT PRIMARY KEY,
  estimated_neurons INTEGER NOT NULL DEFAULT 0,
  model_calls INTEGER NOT NULL DEFAULT 0
);
