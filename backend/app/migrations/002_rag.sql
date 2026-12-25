CREATE TABLE IF NOT EXISTS forge.rag_files (
    project_id uuid REFERENCES forge.projects(id) ON DELETE CASCADE,
    path text NOT NULL,
    digest text NOT NULL,
    version integer NOT NULL,
    PRIMARY KEY (project_id, path)
);

CREATE TABLE IF NOT EXISTS forge.rag_chunks (
    id bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    project_id uuid NOT NULL,
    path text NOT NULL,
    symbol text NOT NULL,
    start_line integer NOT NULL CHECK (start_line >= 1),
    end_line integer NOT NULL CHECK (end_line >= start_line),
    content text NOT NULL,
    digest text NOT NULL,
    occurrence integer NOT NULL,
    version integer NOT NULL,
    FOREIGN KEY (project_id, path) REFERENCES forge.rag_files ON DELETE CASCADE,
    UNIQUE (project_id, path, version, digest, occurrence)
);
