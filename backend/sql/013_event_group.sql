-- Event Groups (see GLOSSARY.md: News). The news tables are emptied here
-- and rebuilt by scraping every News Post again.
TRUNCATE news_post, game_event, news_scrape_run RESTART IDENTITY;

-- An Event Group's period is derived from its Game Events, not stored.
CREATE TABLE event_group (
    id            SERIAL PRIMARY KEY,
    news_post_id  INTEGER NOT NULL REFERENCES news_post(id) ON DELETE CASCADE,
    name          TEXT NOT NULL,
    UNIQUE (news_post_id, name)
);

ALTER TABLE game_event
    ADD COLUMN event_group_id INTEGER REFERENCES event_group(id) ON DELETE SET NULL,
    -- A name repeated with only a trailing "Event" added is the same Game Event.
    ADD COLUMN identity_name TEXT GENERATED ALWAYS AS (regexp_replace(name, '\s+Event$', '', 'i')) STORED,
    DROP CONSTRAINT game_event_kind_name_start_at_end_at_key,
    ADD CONSTRAINT game_event_identity_key UNIQUE (kind, identity_name, start_at, end_at);

CREATE INDEX idx_game_event_event_group_id ON game_event (event_group_id);

ALTER TABLE event_group ENABLE ROW LEVEL SECURITY;
