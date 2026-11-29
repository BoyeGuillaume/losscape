-- Finding runs by part of their name, or of an alias (the command palette): trigram indexes,
-- for `LIKE '%…%'` without reading every run. pg_trgm is a trusted extension: the database's
-- owner may create it.
CREATE EXTENSION IF NOT EXISTS pg_trgm;
CREATE INDEX runs_name_trgm ON runs USING GIN (lower(name) gin_trgm_ops);
CREATE INDEX run_aliases_alias_trgm ON run_aliases USING GIN (lower(alias) gin_trgm_ops);
