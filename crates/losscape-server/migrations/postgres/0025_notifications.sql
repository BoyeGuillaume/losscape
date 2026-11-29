-- Notifications: a run started or ended (finished, failed, killed, crashed), for each member of
-- its project who wants to know (`notification_settings`, by default only about their own
-- runs) and hasn't muted it (`run_mutes`).

-- Who started a run (with which account's key): "my runs". Unknown for runs from before.
ALTER TABLE runs ADD COLUMN created_by BIGINT REFERENCES users (id) ON DELETE SET NULL;
-- When a run's crash was announced; cleared by its heartbeats, so a run that comes back and
-- crashes again is announced again.
ALTER TABLE runs ADD COLUMN crash_notified_at TIMESTAMPTZ;
-- Runs that went silent before notifications existed aren't announced now.
UPDATE runs SET crash_notified_at = now()
WHERE state = 'running' AND heartbeat_at < now() - interval '2 minutes';

CREATE TABLE notification_settings (
    user_id     BIGINT NOT NULL REFERENCES users (id) ON DELETE CASCADE,
    project_id  BIGINT NOT NULL REFERENCES projects (id) ON DELETE CASCADE,
    level       TEXT NOT NULL CHECK (level IN ('all', 'mine', 'none')),
    PRIMARY KEY (user_id, project_id)
);

CREATE TABLE run_mutes (
    user_id  BIGINT NOT NULL REFERENCES users (id) ON DELETE CASCADE,
    run_id   UUID NOT NULL REFERENCES runs (id) ON DELETE CASCADE,
    PRIMARY KEY (user_id, run_id)
);
CREATE INDEX run_mutes_run ON run_mutes (run_id);

CREATE TABLE notifications (
    id          BIGSERIAL PRIMARY KEY,
    user_id     BIGINT NOT NULL REFERENCES users (id) ON DELETE CASCADE,
    run_id      UUID NOT NULL REFERENCES runs (id) ON DELETE CASCADE,
    kind        TEXT NOT NULL
                CHECK (kind IN ('started', 'finished', 'failed', 'killed', 'crashed')),
    created_at  TIMESTAMPTZ NOT NULL DEFAULT now(),
    read_at     TIMESTAMPTZ
);
CREATE INDEX notifications_user ON notifications (user_id, id DESC);
CREATE INDEX notifications_run ON notifications (run_id);
CREATE INDEX notifications_unread ON notifications (user_id) WHERE read_at IS NULL;
