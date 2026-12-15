CREATE TABLE IF NOT EXISTS ideas (
    id bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    title text NOT NULL CHECK (char_length(title) BETWEEN 1 AND 100 AND btrim(title) <> ''),
    description text NOT NULL CHECK (char_length(description) BETWEEN 1 AND 2000 AND btrim(description) <> ''),
    status text NOT NULL CHECK (status IN ('spark', 'developing', 'concept')),
    cover smallint NOT NULL CHECK (cover BETWEEN 0 AND 5),
    archived boolean NOT NULL DEFAULT false,
    created_at timestamptz NOT NULL DEFAULT now(),
    updated_at timestamptz NOT NULL DEFAULT now()
);

-- Phase 2 did not distinguish automatic covers from deliberate choices.
-- Retain every existing index but display it only after an explicit selection.
ALTER TABLE ideas ADD COLUMN IF NOT EXISTS cover_selected boolean NOT NULL DEFAULT false;

CREATE TABLE IF NOT EXISTS idea_workshops (
    idea_id bigint PRIMARY KEY REFERENCES ideas(id) ON DELETE CASCADE,
    original jsonb NOT NULL,
    revision bigint NOT NULL DEFAULT 0,
    mode text NOT NULL DEFAULT 'discover' CHECK (mode IN ('discover', 'refine', 'start')),
    finished boolean NOT NULL DEFAULT false,
    concept jsonb,
    through_step bigint NOT NULL DEFAULT 0
);

-- Preserve the first known wording even after the editable title/description change.
INSERT INTO idea_workshops (idea_id, original)
SELECT id, jsonb_build_object('title', title, 'description', description)
FROM ideas ON CONFLICT (idea_id) DO NOTHING;

CREATE TABLE IF NOT EXISTS idea_steps (
    id bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    idea_id bigint NOT NULL REFERENCES idea_workshops(idea_id) ON DELETE CASCADE,
    mode text NOT NULL CHECK (mode IN ('discover', 'refine', 'start')),
    payload jsonb NOT NULL,
    state text NOT NULL DEFAULT 'open' CHECK (state IN ('open', 'answered', 'skipped', 'replaced')),
    decision jsonb,
    created_at timestamptz NOT NULL DEFAULT now(),
    CHECK ((state = 'answered') = (decision IS NOT NULL))
);
CREATE INDEX IF NOT EXISTS idea_steps_history ON idea_steps (idea_id, id);
CREATE UNIQUE INDEX IF NOT EXISTS idea_steps_current ON idea_steps (idea_id) WHERE state = 'open';

CREATE TABLE IF NOT EXISTS idea_entries (
    id bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    idea_id bigint NOT NULL REFERENCES idea_workshops(idea_id) ON DELETE CASCADE,
    body text NOT NULL,
    section text NOT NULL DEFAULT '',
    picture bytea,
    mime text,
    tool text,
    confirmed boolean NOT NULL DEFAULT true,
    CHECK (confirmed OR tool IS NOT NULL),
    CHECK (body <> '' OR picture IS NOT NULL)
);
CREATE INDEX IF NOT EXISTS idea_entries_by_idea ON idea_entries (idea_id, id);
