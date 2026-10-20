CREATE SCHEMA IF NOT EXISTS forge;
CREATE TABLE IF NOT EXISTS forge.projects (
    id uuid PRIMARY KEY,
    name text NOT NULL,
    path text NOT NULL UNIQUE,
    selected_file text NOT NULL DEFAULT '',
    opened_at timestamptz NOT NULL DEFAULT now()
);
CREATE TABLE IF NOT EXISTS forge.conversations (
    id uuid PRIMARY KEY,
    project_id uuid NOT NULL REFERENCES forge.projects(id),
    title text NOT NULL DEFAULT 'New conversation',
    created_at timestamptz NOT NULL DEFAULT now(),
    updated_at timestamptz NOT NULL DEFAULT now()
);
CREATE TABLE IF NOT EXISTS forge.messages (
    seq bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    id uuid NOT NULL UNIQUE,
    conversation_id uuid NOT NULL REFERENCES forge.conversations(id),
    role text NOT NULL CHECK (role IN ('user', 'assistant')),
    content text NOT NULL,
    payload jsonb NOT NULL DEFAULT '{}',
    created_at timestamptz NOT NULL DEFAULT now()
);
CREATE INDEX IF NOT EXISTS messages_conversation_seq ON forge.messages(conversation_id, seq);
CREATE INDEX IF NOT EXISTS conversations_project_updated ON forge.conversations(project_id, updated_at DESC);
ALTER TABLE forge.conversations ADD COLUMN IF NOT EXISTS pinned boolean NOT NULL DEFAULT false;
ALTER TABLE forge.conversations ADD COLUMN IF NOT EXISTS archived boolean NOT NULL DEFAULT false;
