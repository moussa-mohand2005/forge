CREATE TABLE IF NOT EXISTS forge.rag_status (
    project_id uuid PRIMARY KEY REFERENCES forge.projects(id) ON DELETE CASCADE,
    updated_at timestamptz NOT NULL DEFAULT now()
);
