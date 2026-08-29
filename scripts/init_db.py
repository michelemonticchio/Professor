"""Crea tabelle e gli indici che SQLAlchemy da solo non esprime.

Uso: python -m scripts.init_db
"""
from sqlalchemy import text

from professore.db import engine
from professore.models import Base

# La colonna `tsv` è dichiarata nel modello e popolata dall'ingestione con la
# configurazione linguistica del corso; qui si crea solo l'indice.
EXTRA_DDL = [
    "CREATE EXTENSION IF NOT EXISTS vector",
    "CREATE EXTENSION IF NOT EXISTS pg_trgm",
    "CREATE EXTENSION IF NOT EXISTS unaccent",
    "CREATE INDEX IF NOT EXISTS ix_chunks_tsv ON chunks USING GIN (tsv)",
    # HNSW: ricerca approssimata, latenza sub-lineare sul numero di chunk.
    # Cosine perché gli embedding e5 sono normalizzati.
    """CREATE INDEX IF NOT EXISTS ix_chunks_embedding ON chunks
       USING hnsw (embedding vector_cosine_ops) WITH (m = 16, ef_construction = 64)""",
    """CREATE INDEX IF NOT EXISTS ix_concepts_embedding ON concepts
       USING hnsw (embedding vector_cosine_ops)""",
    "CREATE INDEX IF NOT EXISTS ix_concepts_name_trgm ON concepts USING GIN (name gin_trgm_ops)",
]


def main() -> None:
    with engine.begin() as conn:
        for stmt in EXTRA_DDL[:3]:
            conn.execute(text(stmt))
    Base.metadata.create_all(engine)
    with engine.begin() as conn:
        for stmt in EXTRA_DDL[3:]:
            conn.execute(text(stmt))
    print("Schema pronto.")


if __name__ == "__main__":
    main()
