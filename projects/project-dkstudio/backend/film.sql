CREATE TABLE IF NOT EXISTS films (
 id bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
 title text NOT NULL, target integer NOT NULL, revision bigint NOT NULL DEFAULT 0
);
CREATE TABLE IF NOT EXISTS film_projects (
 film_id bigint REFERENCES films ON DELETE CASCADE,
 idea_id bigint REFERENCES ideas ON DELETE RESTRICT,
 position integer NOT NULL, PRIMARY KEY(film_id,idea_id)
);
CREATE INDEX IF NOT EXISTS films_by_project ON film_projects(idea_id);
CREATE TABLE IF NOT EXISTS film_runs (
 id bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
 film_id bigint REFERENCES films ON DELETE CASCADE,
 created_at timestamptz NOT NULL DEFAULT now(),
 analysis jsonb NOT NULL, decision jsonb NOT NULL
);
CREATE TABLE IF NOT EXISTS film_acts (
 id bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
 film_id bigint NOT NULL REFERENCES films ON DELETE CASCADE,
 position integer NOT NULL, title text NOT NULL, purpose text NOT NULL
);
CREATE TABLE IF NOT EXISTS film_scenes (
 id bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
 act_id bigint NOT NULL REFERENCES film_acts ON DELETE CASCADE,
 position integer NOT NULL, title text NOT NULL
);
CREATE TABLE IF NOT EXISTS film_quests (
 id bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
 scene_id bigint NOT NULL REFERENCES film_scenes ON DELETE CASCADE,
 position integer NOT NULL, title text NOT NULL, guidance jsonb NOT NULL,
 status text NOT NULL CHECK(status IN ('open','done','skipped')),
 priority text NOT NULL, interval_days integer NOT NULL,
 raw_seconds int NOT NULL, cut_seconds int NOT NULL, overlay boolean NOT NULL
);
CREATE TABLE IF NOT EXISTS film_events (
 id bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
 quest_id bigint NOT NULL REFERENCES film_quests ON DELETE CASCADE,
 occurred_at timestamptz NOT NULL, milestone text NOT NULL
);
CREATE TABLE IF NOT EXISTS film_media (
 id uuid PRIMARY KEY, idea_id bigint NOT NULL REFERENCES ideas ON DELETE RESTRICT,
 name text NOT NULL, bytes bigint NOT NULL, duration double precision,
 recorded_at timestamptz, received bigint NOT NULL DEFAULT 0,
 created_at timestamptz NOT NULL DEFAULT now(), ready boolean NOT NULL DEFAULT false
);
CREATE INDEX IF NOT EXISTS media_by_project ON film_media(idea_id);
ALTER TABLE film_media ADD COLUMN IF NOT EXISTS sha256 text;
CREATE TABLE IF NOT EXISTS film_takes (
 event_id bigint REFERENCES film_events ON DELETE CASCADE,
 media_id uuid REFERENCES film_media ON DELETE RESTRICT,
 PRIMARY KEY(event_id,media_id)
);

CREATE TABLE IF NOT EXISTS film_jobs (
 id bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
 project bigint NOT NULL REFERENCES ideas ON DELETE CASCADE,
 request jsonb NOT NULL,
 state text NOT NULL DEFAULT 'queued' CHECK (state IN ('queued','running','failed','done')),
 phase text NOT NULL DEFAULT 'queued', completed integer NOT NULL DEFAULT 0,
 total integer NOT NULL DEFAULT 0, checkpoints jsonb NOT NULL DEFAULT '{}',
 film_id bigint REFERENCES films ON DELETE SET NULL, error text,
 calls integer NOT NULL DEFAULT 0, measured integer NOT NULL DEFAULT 0,
 input_tokens bigint NOT NULL DEFAULT 0, output_tokens bigint NOT NULL DEFAULT 0,
 model text, cost_usd double precision,
 created_at timestamptz NOT NULL DEFAULT now(), started_at timestamptz,
 updated_at timestamptz NOT NULL DEFAULT now(), elapsed double precision NOT NULL DEFAULT 0
);
CREATE UNIQUE INDEX IF NOT EXISTS film_job_active ON film_jobs(project) WHERE state IN ('queued','running');
CREATE INDEX IF NOT EXISTS film_jobs_latest ON film_jobs(project,id DESC);
