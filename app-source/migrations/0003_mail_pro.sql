
ALTER TABLE users
ADD COLUMN mail_pro INTEGER NOT NULL DEFAULT 0;

CREATE TABLE IF NOT EXISTS permanent_mailboxes (
  id TEXT PRIMARY KEY,
  user_id TEXT NOT NULL UNIQUE,
  email TEXT NOT NULL UNIQUE,
  created_at INTEGER NOT NULL,
  FOREIGN KEY (user_id) REFERENCES users(id) ON DELETE CASCADE
);

CREATE TABLE IF NOT EXISTS permanent_messages (
  id TEXT PRIMARY KEY,
  mailbox_id TEXT NOT NULL,
  sender TEXT NOT NULL,
  recipient TEXT NOT NULL,
  subject TEXT NOT NULL,
  body_text TEXT NOT NULL,
  received_at INTEGER NOT NULL,
  FOREIGN KEY (mailbox_id)
    REFERENCES permanent_mailboxes(id) ON DELETE CASCADE
);

CREATE INDEX IF NOT EXISTS idx_permanent_messages_mailbox
ON permanent_messages(mailbox_id, received_at);
