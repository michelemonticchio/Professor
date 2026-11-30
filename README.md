# Professore

A tutor that starts out knowing nothing. Give it a folder of material — lecture notes, slides, scanned PDFs, even nested in subfolders — and it analyzes it, reconstructs its conceptual structure, and derives from that a path of detailed lessons with exercises and progress tracking.

There is one project constraint: **it must not summarize**. A summary is what an LLM produces by default when faced with a lot of text, and it's useless to someone trying to learn. Here the system does the opposite — it expands the implicit steps, shows the arithmetic the textbook skips, and every claim stays traceable to the page it comes from.

---

## Table of contents

- [How it works](#how-it-works)
- [Quick start](#quick-start)
- [Architectural decisions](#architectural-decisions)
- [Project structure](#project-structure)
- [API](#api)
- [Evaluation](#evaluation)
- [Costs](#costs)
- [Known limitations](#known-limitations)
- [Roadmap](#roadmap)

---

## How it works

```
  folder of material
          │
          ▼
   ┌─────────────┐   recursive walk, dedup by SHA-256 hash
   │  INGESTION  │   anti-noise filters, source metadata adapters
   │             │   PDF/DOCX/PPTX/MD/HTML/image parsers, OCR on scans
   │             │   formula recognition on math-heavy pages only
   │             │   structural chunking (never crosses a section boundary)
   └──────┬──────┘   local multilingual embeddings
          ▼
   ┌─────────────┐   MAP     concept extraction over chunk groups
   │  KNOWLEDGE  │   REDUCE  semantic dedup (cosine + LLM confirmation)
   │    GRAPH    │   LINK    prerequisite edges over sliding windows
   │             │   ORDER   cycle breaking + topological sort
   └──────┬──────┘
          ▼
   ┌─────────────┐   hybrid retrieval (dense + lexical, fused with RRF)
   │  TEACHING   │   lesson generation with mandatory citations
   │             │   citation verification → groundedness score
   └──────┬──────┘
          ▼
   ┌─────────────┐   exercises calibrated to the concept
   │   STUDENT   │   rubric-based grading
   │    MODEL    │   Bayesian Knowledge Tracing + spaced review
   └─────────────┘
```

The central piece is the **prerequisite graph**. It isn't an index: it's a DAG where an edge `A → B` means "without A, B doesn't make sense." Lesson order is a topological sort over that graph, and this guarantees by construction that no topic is ever presented before what it presupposes — a property the eval harness verifies as a regression test.

---

## Quick start

```bash
git clone <repo> && cd professore
cp .env.example .env          # set ANTHROPIC_API_KEY
docker compose up -d --build
docker compose exec api python -m scripts.init_db
```

Put your material in `./data/` (mounted as `/data` in the container) and run the pipeline:

```bash
docker compose exec api python -m scripts.ingest \
    --path /data/AnalisiMatematica --course "Analisi 1"
```

Typical output:

```
[1/2] Ingesting material...
        files: 34
          new: 34
       chunks: 1187
        pages: 892
[2/2] Extracting concepts and prerequisites...
   raw_concepts: 611
       concepts: 208
          edges: 341
  cycles_broken: 4
      max_depth: 11

   LLM cost: $0.9130

First scheduled lessons:
     1. [d1] The set of real numbers
     2. [d2] Supremum and infimum
     3. [d2] Numerical sequences
     ...
```

Then:

- API and interactive docs at http://localhost:8000/docs
- Streamlit interface at http://localhost:8501
- React interface (sidebar with theme areas/courses, persistent per-course chat) — requires Node.js, not started by `docker compose`: see `frontend/README.md`

Without Docker: you need a Postgres 16 with the `pgvector` extension, `tesseract-ocr` with the language packs, and `pip install -r requirements.txt`.

---

## Architectural decisions

The choices below are the ones with reasonable alternatives. For each, the reason and the price paid.

### A single Postgres instead of a dedicated vector DB

`pgvector` for dense search, `tsvector` for lexical search, relational tables for everything else. A separate vector store (Qdrant, Pinecone, Weaviate) would give more expressive filters and faster indexes on huge collections, but it would introduce two sources of truth to keep in sync and a second service to operate.

At this scale — tens of thousands of chunks per course — HNSW on pgvector is more than sufficient, and in exchange you get ACID transactions: if ingesting a file fails halfway through, the rollback takes chunks and embeddings down together, with no orphans.

### Noise is inferred from the data, not hardcoded

A real folder of material doesn't contain only material. Measured on an
MIT OpenCourseWare export (6.551J, 103 files): 49 HTML pages that were 84%
repeated navigation, a vendored JavaScript library complete with its
`CONTRIBUTING.md`, 21 logos and buttons that ended up going through OCR, and
a `robots.txt`. 29% of chunks were junk.

The most interesting filter is the boilerplate one: instead of writing rules
for OCW specifically, it collects every line of text from the course's HTML
pages and discards the ones present in more than 80% of pages. The template
is inferred from the data, so it works identically on a Moodle export or on
pages saved with `wget`. Below four pages the filter disables itself
automatically: the statistic wouldn't hold up, and removing real content is
worse than keeping some noise.

Result: 103 files → 81, 430 chunks → 319, and the share of real content goes
from 71% to 96%.

### Adapters: use the metadata instead of re-inferring it

Many folders are exports from platforms that carry along titles and
descriptions written by the instructor. The OCW sidecar for lecture 7 reads
"Circuit Descriptions of a Real Acoustic System, Acoustic Element Values and
Physics Two Terminal Elements" — that's already a list of concepts, and it's
more reliable than any inference run on the PDF itself.

The core doesn't know about any specific platform: it asks the registry
whether anyone recognizes the folder and, if no one answers, it proceeds
without one. Adding a platform means writing a class with `detect` and
`extract`.

A side effect worth having on its own: citations. Without an adapter a
lesson would cite
`static_resources/00610bbb35656bb99990aa06a6b78205_lec_7_2004.pdf`; with the
adapter it cites "Lecture 7 (2004)."

### Formulas: choosing which pages are worth the cost

Text extraction flattens math — a fraction becomes two lines, superscripts
disappear. A vision model (Nougat) reads the rendered page and returns
LaTeX, but on CPU it costs minutes per page: running it on the entire course
is not sustainable.

So `math_density` assigns every page a "mathiness" score using a
character-based heuristic, and only pages above the threshold go to the
model. The threshold is calibrated on real data: across the 334 pages of the
reference course the median per-document density is 0.018 and the most
math-heavy lectures reach 0.18, so 0.06 selects about a fifth of the pages.
The heuristic doesn't need to be precise, it needs to be cautious — a false
positive costs time, a false negative loses a formula.

Recognition is disabled by default, and if the dependencies are missing the
pipeline logs a warning and continues: it's an enhancement, not a
requirement.

### Course language propagates all the way to Postgres

`Course.language` existed but nothing used it: full-text search always ran
with the Italian configuration and OCR always ran with `ita+eng`. On an
English course that means the wrong stemming and stopwords — degraded
retrieval with no visible error.

Now the `tsv` column is no longer GENERATED but is populated at ingestion
time with the course's language configuration, and the query uses the same
one. Cost: application code becomes responsible for populating it. Benefit:
courses in different languages can coexist in the same database, which a
generated column can't do because it can't depend on another table.

### Hybrid retrieval, fused with Reciprocal Rank Fusion

Dense search understands paraphrases but misses rare terms: a symbol, an acronym, the name of a theorem the embedding model never encountered. Postgres full-text finds those exactly but doesn't generalize. On educational material — dense with notation and proper nouns — you need both.

To fuse them, RRF instead of a weighted sum of scores: cosine distance and `ts_rank` live on incomparable scales that are unstable from query to query, so a linear combination would need constant recalibration. RRF only uses **rank position**, not the score, and is robust without tuning.

On top of the fusion sits **MMR**: without it, the top *k* results are often five rephrasings of the same paragraph, because textbooks repeat themselves. Building a lesson requires complementary sources.

### Local embeddings

`intfloat/multilingual-e5-base` on CPU. Zero marginal cost per indexed page, no study data ever leaves the machine, no second provider dependency. A paid model would give a few extra points of retrieval quality; against indexing thousands of pages, it doesn't pay off.

Non-obvious detail: e5 requires the `query:` and `passage:` prefixes. Omitting them is the most common mistake with this model family and silently degrades retrieval.

### The graph is extracted map-reduce style, not in one pass

The material doesn't fit in any context window, however large. Concepts are extracted in groups of chunks, then deduplicated.

**Dedup is the critical step**: the same concept emerges from different chapters under different names, and without merging, the graph becomes a cloud of synonyms. The strategy is union-find over a cosine-similarity graph: above 0.965 it merges automatically, between 0.90 and 0.965 a cheap model decides in batch, below that they're distinct concepts. Only the ambiguous band costs a call, and the comparisons are O(n²) on vectors — not on LLM calls.

### Cycles are broken, not ignored

An LLM proposing prerequisite edges produces cycles: circular definitions genuinely exist in textbooks. The minimum Feedback Arc Set is NP-hard, so the standard greedy heuristic is used — while a cycle exists, remove the lowest-confidence edge.

Removed edges aren't deleted: they stay in the table with `removed_by_cycle_break = true`. A cycle flags a spot where the material chases its own tail, and that's diagnostic information as useful to the student as it is to the system.

### Topological sort has a pedagogical tie-break

Kahn's algorithm leaves the choice among available nodes unconstrained. Here the choice isn't arbitrary: given equal constraints, prefer the **easier** concept (you don't open a course with the hard part), then the one that **unlocks the most downstream concepts** (maximize progress), then the name — only to make the output deterministic, and therefore testable.

### Citations are verified, not hoped for

Every lesson cites excerpts with `[S1]`, `[S2]` markers. After generation, `check_grounding` checks that every marker points to an excerpt **actually provided to the model**, and computes three numbers: marker validity, citation density, source coverage. The composite score is saved with the lesson and shown to the user as a traffic light.

This is the difference between a trustworthy tutor and a plausible text generator: a fabricated source gets caught, not published.

### Student model: BKT, not percentage of correct answers

The average of correct answers can't tell "three mistakes at the start then always right" apart from "always right then three mistakes at the end," doesn't account for the fact that a multiple-choice question gets guessed right one time in four, and doesn't produce a probability you can use to decide whether to move on.

BKT is a two-state HMM with four parameters (`p_init`, `p_learn`, `p_slip`, `p_guess`) and solves all three problems while staying interpretable. The guess rate is per question type: 0.5 for true/false, 0.05 for an exercise. Without this correction, a lucky streak of guessed true/false answers pushes estimated mastery close to 1.

On top of BKT sits an SM-2-style review scheduler, because knowing isn't enough — it has to be maintained.

### Model routing

Three models for three tiers of task difficulty: Sonnet to generate lessons and extract concepts, Haiku for dedup and grading closed-form questions. Multiple-choice answers never go through the LLM at all — comparing `"B" == "B"` in Python costs nothing.

The professor's system prompt is static across lessons, so it's marked cacheable: on a two-hundred-lesson course, you pay for it once instead of two hundred times.

### Synchronous FastAPI, jobs in BackgroundTasks

Endpoints are defined with `def`, not `async def`: FastAPI runs them in a thread pool, so the synchronous DB doesn't block the event loop, and the complexity of async SQLAlchemy — which doesn't pay off at this scale — is avoided.

Long-running jobs (ingestion, graph building) run in `BackgroundTasks`, but their **state lives in a table**, not in memory. This is the project's deliberate trade-off: it works with a single instance, and moving to RQ or Celery will mean changing the line that schedules the job, not the data model.

---

## Project structure

```
professore/
├── config.py              settings from .env
├── lang.py                course language -> Postgres, Tesseract
├── db.py                  engine and sessions
├── models.py              schema (16 tables)
├── schemas.py             API contracts
├── ingestion/
│   ├── walker.py          recursive scan, dedup by hash
│   ├── noise.py           boilerplate, assets, icons, hashed filenames
│   ├── adapters/          per-platform metadata (base + mit-ocw)
│   ├── parsers.py         PDF/DOCX/PPTX/MD/HTML/images + OCR
│   ├── formulas.py        math density + LaTeX recognizers
│   ├── chunker.py         structural chunking with page tracking
│   └── pipeline.py        idempotent orchestration
├── knowledge/
│   ├── embeddings.py      multilingual e5, lazy loading
│   ├── extractor.py       map-reduce: extract → dedup → link → order
│   └── graph.py           DAG, cycle breaking, topological sort  ← pure module
├── retrieval/
│   └── hybrid.py          dense + lexical, RRF, MMR
├── teaching/
│   ├── prompts.py         the professor's "character"
│   ├── chat.py            persistent per-course chat (reuses hybrid retrieval)
│   ├── lesson.py          generation + citation verification
│   └── practice.py        exercises and grading
├── student/
│   └── bkt.py             knowledge tracing + review  ← pure module
├── llm/
│   ├── client.py          Claude: caching, retries, token accounting
│   ├── pricing.py         price list
│   └── recorder.py        cost persistence
└── api/                   FastAPI

app/streamlit_app.py       original student interface (REST calls only)
frontend/                  React interface: theme areas/courses sidebar, persistent per-course chat,
                           programma/lezione/esercitazione/progressi/materiale tabs
evals/harness.py           quality metrics
tests/                     81 tests, no DB and no network
scripts/                   init_db, ingest
```

The two modules marked **pure** (`graph.py`, `bkt.py`) depend on neither the database nor the API: they contain the algorithmic logic and are testable in isolation.

---

## API

| Method | Endpoint | What it does |
|---|---|---|
| `POST` | `/areas` | Create a theme area (groups courses in the sidebar) |
| `GET` | `/areas` | List theme areas |
| `DELETE` | `/areas/{id}` | Delete an area (its courses become unassigned) |
| `POST` | `/courses` | Register a course on a folder |
| `PATCH` | `/courses/{id}` | Rename a course or move it to another area |
| `POST` | `/courses/{id}/ingest` | Start ingestion (async job) |
| `POST` | `/courses/{id}/build-graph` | Extract concepts and prerequisites |
| `GET` | `/courses/{id}/graph` | Full graph with statistics |
| `GET` | `/courses/{id}/syllabus` | Lesson sequence |
| `GET` | `/courses/{id}/jobs` | Job progress and cost |
| `GET` | `/courses/{id}/chat` | Persistent chat history for the course (per student) |
| `POST` | `/courses/{id}/chat` | Send a message in the course's persistent chat |
| `POST` | `/lessons/concept/{id}` | Generate or retrieve the lesson |
| `POST` | `/lessons/{id}/ask` | Follow-up question |
| `POST` | `/practice/concept/{id}/questions` | Generate exercises |
| `POST` | `/practice/questions/{id}/answer` | Grading and feedback |
| `GET` | `/progress/{student}/course/{course}` | Mastery, reviews, next topics |
| `GET` | `/progress/costs` | Aggregated spend by purpose |

Full interactive documentation at `/docs`.

---

## Evaluation

```bash
pytest -q                                    # 47 unit tests, ~2s, offline
python -m evals.harness --course <uuid>      # quality metrics on a course
```

The harness measures seven things:

| Metric | What it captures | Threshold |
|---|---|---|
| `citation_validity` | markers that point to real sources | **1.0** — below this, the model is fabricating |
| `citation_density` | paragraphs with at least one source | > 0.7 |
| `source_coverage` | material actually used | indicative |
| `syllabus_validity` | no concept appears before its prerequisites | **1.0** — regression test on the sort |
| `lesson_depth` | lesson length / source length | **> 1.0** — below this, it's summarizing |
| `question_quality` | do questions test understanding or memory? | LLM judgment on a sample |
| `cost_per_lesson_usd` | average cost per lesson | — |

`lesson_depth` is the metric that keeps the whole project honest: if it drops below 1, the system has gone back to compressing the material instead of teaching it, and that's a failure even if every other metric is green.

Unit tests cover the algorithms, not LLM integration: topological sort and determinism, cycle breaking on the weakest edge, BKT updates and edge-case behavior, RRF fusion, detection of fabricated citations, chunking with overlap and rejoining hyphenated words.

---

## Costs

Orders of magnitude measured on a ~900-page course (actual values depend on the material and the price list):

| Phase | Cost | Notes |
|---|---|---|
| Ingestion | $0 | local embeddings |
| Graph construction | ~$0.90 | once per course |
| Lesson | ~$0.03 | system prompt cached |
| Practice (5 questions) | ~$0.01 | |
| Open-answer grading | ~$0.001 | Haiku |

`GET /progress/costs` shows the actual breakdown by purpose and model. Every job has a configurable spending cap (`MAX_JOB_COST_USD`) beyond which it stops instead of continuing.

---

## Known limitations

These are real limitations, not false modesty.

- **Formula recognition is wired in but not validated.** The selection heuristic is calibrated on real data and tested; Nougat's output quality on the selected pages is not, because the model has never actually been run yet.
- **Figures are ignored.** Charts and diagrams get OCR'd as text or lost entirely. A multimodal model over the pages would fix this, at a different cost.
- **Only one adapter.** It exists only for MIT OpenCourseWare. Moodle, Canvas, and Notion have comparable metadata and aren't covered.
- **BKT estimates one concept at a time**, without propagating information along the graph: getting an advanced concept wrong should lower confidence in its prerequisites, and today it doesn't.
- **BKT parameters are fixed**, not learned from data. With enough attempts they could be estimated per concept via EM.
- **Single instance only.** `BackgroundTasks` doesn't survive a restart: an interrupted job has to be relaunched by hand (ingestion is idempotent, so it resumes without duplicating work).
- **Graph quality depends on the material.** On fragmentary notes the extracted concepts are noisy, and no amount of sorting rescues incoherent input.

---

## Roadmap

1. External worker (RQ) and resuming interrupted jobs
2. Validate Nougat on the selected pages and measure its effect on lessons
3. Mastery propagation along the prerequisite graph
4. Adapters for Moodle and Canvas
5. Figure understanding with a multimodal model
6. Interactive graph visualization in the React frontend (the frontend itself — sidebar, per-course chat, lesson/practice/progress tabs — now exists; the graph is still shown as a stats/list view, not a visual graph)
7. Estimating BKT parameters from usage data

---

## License

MIT.
