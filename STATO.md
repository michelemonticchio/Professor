# STATO — leggere per primo

Handoff compatto per riprendere il lavoro a freddo. Il README spiega *perché*; qui c'è *dove sono* e *cosa non rompere*.
Aggiornare le sezioni STATO / TODO / LOG a fine sessione.

## Progetto
Professore — tutor che ingerisce una cartella di materiale didattico, ne estrae un DAG di concetti con prerequisiti, e ne deriva lezioni dettagliate con citazioni verificabili + esercizi + tracciamento padronanza.
Stack: Python 3.12 · FastAPI (sync, threadpool) · Postgres 16 + pgvector · Claude API · sentence-transformers locali · Streamlit · Docker.
Owner: Michele, ing. informatico, magistrale in avvio. Progetto = portfolio + possibile tesi. Italiano ovunque (codice, commenti, prompt, UI).

## Stato: 2026-08-16 — scaffold + filtri/adapter/formule, MAI ESEGUITO END-TO-END
Fatto: schema (13 tab) · ingestione multi-formato · filtri anti-rumore · adapter metadati · riconoscimento formule · grafo concetti · retrieval ibrido · lezioni con grounding · BKT+SM-2 · 19 endpoint · UI Streamlit · eval harness · 79 test.
Verificato: pytest 79/79 · ruff clean · DDL Postgres compila · OpenAPI genera · walker+parser+chunker+adapter su corso MIT reale (vedi Corpus).
**Non verificato**: nessun run contro Postgres reale, nessuna chiamata API Claude reale, Docker mai avviato, embedding mai caricati (~1GB), Nougat mai eseguito. Il primo run reale troverà bug — è atteso, non è un regresso.
Blocco: serve ANTHROPIC_API_KEY in `.env` + `docker compose up` sulla macchina di Michele.

## Corpus di riferimento
MIT OCW 6.551J "Acoustics of Speech and Hearing" (export sito statico, EN). Michele l'ha fornito come esempio del tipo di cartella da gestire.
Misure con i filtri attivi: 103 file → 81 · 430 chunk → 319 · 42/49 pagine HTML scartate (sola navigazione) · 32 documenti arricchiti dai sidecar · contenuto reale 71% → 96%.
Densità matematica: mediana per documento 0.018, massimo 0.18 (lec_15_16) → soglia 0.06 seleziona ~1/5 delle pagine. 2 PDF sono scansioni pure (lab_3, lec_23) e dipendono dall'OCR.

## Mappa (P=puro, senza IO, testato)
```
professore/
  config.py      settings da .env          db.py         engine+sessioni sync
  lang.py        lingua → cfg Postgres + Tesseract
  models.py      13 tabelle                schemas.py    contratti API
  ingestion/  walker(dedup sha256) noise(boilerplate/asset/icone) adapters/(base+mit-ocw)
              parsers(pdf/docx/pptx/md/html/img+OCR+ParseOptions) formulas(densità+Nougat/pix2tex)
              chunker(struttura+pagine) pipeline(idempotente)
  knowledge/  embeddings(e5 lazy) extractor(map-reduce LLM) graph.py[P]
  retrieval/  hybrid(vector+FTS→RRF→MMR)
  teaching/   prompts(carattere prof) lesson(gen+check_grounding) practice(esercizi+correzione)
  student/    bkt.py[P]
  llm/        client(caching+retry+usage) pricing recorder
  api/        main + routes/{courses,lessons,practice,progress}
app/streamlit_app.py  solo REST, zero logica
evals/harness.py  7 metriche + soglie di FAIL
tests/  graph 13 · bkt 11 · chunker 7 · retrieval 7 · grounding 7 — offline, no DB
scripts/  init_db · ingest (pipeline CLI completa)
```

## Invarianti — non violare senza discuterne
1. **Non riassumere.** Le lezioni espandono le fonti. Metrica `lesson_depth` (len lezione / len fonti) deve restare > 1.0.
2. **Citazioni verificate.** Ogni `[Sn]` deve puntare a un estratto realmente passato al modello. `citation_validity` < 1.0 = fonti inventate = bug grave.
3. **Ordine = topological sort.** `Concept.order_index` si scrive solo da `build_curriculum`. `syllabus_validity` deve essere 1.0.
4. **Archi rimossi si marcano, non si cancellano** (`removed_by_cycle_break=True`): sono diagnostica.
5. **e5 richiede prefissi** `query:` / `passage:`. Toglierli degrada il retrieval in silenzio.
6. **`graph.py` e `bkt.py` restano puri.** Niente import di db/llm lì dentro.
7. **Stato job in DB, mai in memoria.** Serve per migrare a RQ senza toccare il modello dati.
8. **Domande chiuse corrette in locale**, mai via LLM.
9. **System prompt del professore statico** → marcato cacheabile. Non interpolarci dentro dati variabili.
10. **Modelli per costo**: Sonnet = lezioni/estrazione, Haiku = dedup/grading. Mai Opus di default.
11. **Filtri anti-rumore deducono, non codificano.** Il boilerplate si ricava dalla frequenza delle righe, non da regole su un sito specifico. Le regole per piattaforma stanno solo negli adapter.
12. **Gli adapter sono opzionali.** `detect` prudente: meglio un falso negativo (nessun metadato) che metadati sbagliati. Un adapter che esplode non deve fermare l'ingestione.
13. **`tsv` e query FTS devono usare la STESSA configurazione linguistica.** Se divergono la ricerca lessicale torna quasi vuota senza dare errore.
14. **Il riconoscimento formule è opt-in e degrada in silenzio.** Dipendenze assenti → warning e si prosegue.

## Comandi
```
docker compose up -d --build && docker compose exec api python -m scripts.init_db
docker compose exec api python -m scripts.ingest --path /data/<X> --course "<Nome>"
pytest -q                                  # offline, ~2s
ruff check professore app tests evals scripts
python -m evals.harness --course <uuid>    # dopo aver generato lezioni
```
UI :8501 · API :8000/docs · materiale in `./data` → `/data` nel container.

## Prima di dichiarare fatto un task
`pytest -q` verde · `ruff check` pulito · se toccato lo schema: DDL compila su dialetto postgresql · se toccati prompt o retrieval: rilanciare `evals.harness` e confrontare con LOG.

## TODO (ordine)
1. Primo run reale end-to-end sul corso MIT → tarare `DEDUP_THRESHOLD` (0.90/0.965) e `LINK_BATCH` (60).
2. Registrare la baseline eval nel LOG.
3. Validare Nougat: `FORMULA_RECOGNITION=nougat`, misurare tempo/pagina e qualità su lec_15_16 (la più matematica).
4. Worker RQ + ripresa job interrotti (oggi BackgroundTasks, 1 istanza sola).
5. Propagare padronanza lungo il grafo (errore su concetto avanzato → abbassa fiducia sui prerequisiti).
6. Adapter Moodle/Canvas.
7. Figure con modello multimodale.
8. Frontend React + grafo interattivo.
9. Stima parametri BKT dai dati (EM).

## Gotcha già risolti — non reintrodurre
- Chunker: se i paragrafi superano il budget di overlap, il carry restava vuoto e l'overlap spariva. Fix: si tiene comunque l'ultimo blocco se ≤ target/2.
- `check_grounding`: un blocco ``` fenced completo dentro un solo paragrafo lasciava `in_code=True` e azzerava i paragrafi. Fix: toggle solo su numero dispari di delimitatori.
- `Usage` porta il campo `model`; il recorder non deve indovinarlo.
- `complete_json` usa prefill assistant `{`/`[` per evitare preamboli discorsivi.
- FastAPI recente espone `_IncludedRouter`: per elencare le route usare `app.openapi()`, non iterare `app.routes`.
- Adapter OCW: il campo `file` del sidecar contiene il percorso pubblico CON prefisso hash, il nome su disco pure. Normalizzare entrambi prima del match, altrimenti 0 documenti agganciati.
- `BoilerplateFilter.remove()` non si chiama `strip()`: su un oggetto non-stringa è fuorviante e ruff lo segnala (B005).
- `import fitz` è deprecato: usare `import pymupdf`.

## Ambiente sandbox (non la macchina di Michele)
Python 3.10, `pip install --break-system-packages`. Niente Docker, niente Postgres, niente GPU. Installati: pytest networkx pydantic pydantic-settings sqlalchemy pgvector numpy anthropic fastapi psycopg. Mancano (non servono ai test): sentence-transformers torch pymupdf python-docx python-pptx pytesseract streamlit.

## LOG
- 2026-08-15 — scaffold iniziale completo. 47 test, ruff clean. Nessuna baseline eval (serve un corso reale).
- 2026-08-16 — analizzato il corpus MIT OCW fornito da Michele. Aggiunti: `noise.py` (boilerplate/asset/icone), `adapters/` (base + mit-ocw), `formulas.py` (densità + Nougat/pix2tex), `lang.py` (lingua → Postgres/Tesseract). `tsv` da GENERATED a popolata in ingestione. `Hit.rel_path` → `Hit.source` (nome leggibile). 79 test. Rumore: 29% → 4%.
