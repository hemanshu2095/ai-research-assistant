-- Application tables. LangGraph creates its own checkpoint tables next to these.

CREATE TABLE IF NOT EXISTS runs (
    id          uuid PRIMARY KEY,
    topic       text        NOT NULL,
    depth       text        NOT NULL,
    status      text        NOT NULL DEFAULT 'queued',
    demo        boolean     NOT NULL DEFAULT false,
    title       text,
    plan        jsonb,
    claims      jsonb,
    review      jsonb,
    report      text,
    notes       jsonb,
    error       text,
    usage       jsonb       NOT NULL DEFAULT '{}',
    created_at  timestamptz NOT NULL DEFAULT now(),
    finished_at timestamptz
);

-- Every step an agent reports. The browser replays these and then follows new ones live.
CREATE TABLE IF NOT EXISTS events (
    id         bigserial PRIMARY KEY,
    run_id     uuid        NOT NULL REFERENCES runs ON DELETE CASCADE,
    agent      text        NOT NULL,
    kind       text        NOT NULL,
    message    text        NOT NULL,
    data       jsonb       NOT NULL DEFAULT '{}',
    created_at timestamptz NOT NULL DEFAULT now()
);
CREATE INDEX IF NOT EXISTS events_by_run ON events (run_id, id);

-- Every page a run found, numbered per run. `content` is filled in when an agent reads the page.
CREATE TABLE IF NOT EXISTS sources (
    run_id    uuid NOT NULL REFERENCES runs ON DELETE CASCADE,
    n         int  NOT NULL,
    url       text NOT NULL,
    title     text NOT NULL,
    published text,
    snippet   text NOT NULL DEFAULT '',
    content   text NOT NULL DEFAULT '',
    PRIMARY KEY (run_id, n),
    UNIQUE (run_id, url)
);

-- Long-term memory: what earlier runs established, searchable by later ones.
CREATE TABLE IF NOT EXISTS memories (
    run_id     uuid PRIMARY KEY REFERENCES runs ON DELETE CASCADE,
    topic      text        NOT NULL,
    summary    text        NOT NULL,
    facts      jsonb       NOT NULL,
    created_at timestamptz NOT NULL DEFAULT now(),
    search     tsvector GENERATED ALWAYS AS (to_tsvector('english', topic || ' ' || summary)) STORED
);
CREATE INDEX IF NOT EXISTS memories_search ON memories USING gin (search);
