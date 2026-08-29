-- Eseguito una sola volta all'inizializzazione del container Postgres.
CREATE EXTENSION IF NOT EXISTS vector;     -- ricerca vettoriale
CREATE EXTENSION IF NOT EXISTS pg_trgm;    -- fuzzy match sui nomi dei concetti
CREATE EXTENSION IF NOT EXISTS unaccent;   -- normalizzazione accenti (italiano)
