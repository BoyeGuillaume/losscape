-- Where notifications go besides the web interface, per user: an email address (confirmed
-- with a code sent to it) and a webhook. And what's waiting to be sent there.
CREATE TABLE notification_channels (
    user_id            BIGINT PRIMARY KEY REFERENCES users (id) ON DELETE CASCADE,
    -- Confirmed: notifications go there when email_on.
    email              TEXT,
    email_on           BOOLEAN NOT NULL DEFAULT false,
    -- Being confirmed: the code sent to it, hashed (SHA-256), until it expires.
    pending_email      TEXT,
    pending_code_hash  TEXT,
    pending_sent_at    TIMESTAMPTZ,
    pending_attempts   INT NOT NULL DEFAULT 0,
    webhook_url        TEXT,
    webhook_format     TEXT NOT NULL DEFAULT 'json'
                       CHECK (webhook_format IN ('json', 'slack', 'discord')),
    webhook_on         BOOLEAN NOT NULL DEFAULT false,
    -- Signs what's posted (HMAC-SHA256), so the receiver can check it came from here.
    webhook_secret     TEXT
);

CREATE TABLE notification_deliveries (
    notification_id  BIGINT NOT NULL REFERENCES notifications (id) ON DELETE CASCADE,
    channel          TEXT NOT NULL CHECK (channel IN ('email', 'webhook')),
    attempts         INT NOT NULL DEFAULT 0,
    next_at          TIMESTAMPTZ NOT NULL DEFAULT now(),
    last_error       TEXT,
    PRIMARY KEY (notification_id, channel)
);
CREATE INDEX notification_deliveries_due ON notification_deliveries (next_at);
