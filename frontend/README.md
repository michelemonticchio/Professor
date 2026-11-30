# Professore — frontend

Interfaccia React: sidebar con aree tematiche e materie, chat persistente per materia, più le tab di
Programma/Lezione/Esercitazione/Progressi/Materiale che già esistevano in `app/streamlit_app.py` (che resta
invariato e continua a funzionare in parallelo).

## Avvio

```bash
cd frontend
npm install
cp .env.example .env     # VITE_API_BASE punta all'API FastAPI, default http://localhost:8000
npm run dev
```

Richiede l'API (`uvicorn professore.api.main:app`) già avviata e il DB con le tabelle create
(`python -m scripts.init_db` — crea anche `theme_areas`, `conversations`, `chat_messages`).
