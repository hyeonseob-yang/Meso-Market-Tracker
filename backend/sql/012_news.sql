-- News Posts and the Game Events they announce (see GLOSSARY.md: News).
-- id is Nexon's own post id.
CREATE TABLE news_post (
    id                 INTEGER PRIMARY KEY,
    title              TEXT NOT NULL,
    category           TEXT NOT NULL,
    published_at       TIMESTAMPTZ NOT NULL,
    url                TEXT NOT NULL,
    -- Game Events found in the post, including repeats owned by earlier posts.
    game_event_count   INTEGER NOT NULL,
    fetched_at         TIMESTAMPTZ NOT NULL DEFAULT now()
);

CREATE INDEX idx_news_post_published_at ON news_post (published_at);

-- A Game Event belongs to the first News Post that announced it.
CREATE TABLE game_event (
    id                 SERIAL PRIMARY KEY,
    news_post_id       INTEGER NOT NULL REFERENCES news_post(id) ON DELETE CASCADE,
    kind               TEXT NOT NULL CHECK (kind IN ('sale', 'event', 'maintenance')),
    name               TEXT NOT NULL,
    start_at           TIMESTAMPTZ NOT NULL,
    end_at             TIMESTAMPTZ NOT NULL,
    start_approximate  BOOLEAN NOT NULL DEFAULT false,
    UNIQUE (kind, name, start_at, end_at)
);

CREATE INDEX idx_game_event_news_post_id ON game_event (news_post_id);
CREATE INDEX idx_game_event_period ON game_event (start_at, end_at);

CREATE TABLE news_scrape_run (
    id         SERIAL PRIMARY KEY,
    ran_at     TIMESTAMPTZ NOT NULL DEFAULT now(),
    succeeded  BOOLEAN NOT NULL,
    error      TEXT
);

ALTER TABLE news_post ENABLE ROW LEVEL SECURITY;
ALTER TABLE game_event ENABLE ROW LEVEL SECURITY;
ALTER TABLE news_scrape_run ENABLE ROW LEVEL SECURITY;
