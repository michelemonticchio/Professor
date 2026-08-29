# Professore

Un tutor che parte ignorante. Gli si dà una cartella di materiale — dispense, slide, appunti, PDF scansionati, anche annidati in sottocartelle — e lui la analizza, ne ricostruisce la struttura concettuale, e da quella deriva un percorso di lezioni dettagliate con esercizi e tracciamento dei progressi.

Il vincolo di progetto è uno: **non deve riassumere**. Un riassunto è ciò che un LLM produce di default davanti a molto testo, ed è inutile per chi deve imparare. Qui il sistema fa l'opposto — espande i passaggi impliciti, mostra i conti che il libro salta, e ogni affermazione resta tracciabile alla pagina da cui viene.

---

## Indice

- [Come funziona](#come-funziona)
- [Avvio rapido](#avvio-rapido)
- [Decisioni architetturali](#decisioni-architetturali)
- [Struttura del progetto](#struttura-del-progetto)
- [API](#api)
- [Valutazione](#valutazione)
- [Costi](#costi)
- [Limiti noti](#limiti-noti)
- [Roadmap](#roadmap)

---

## Come funziona

```
  cartella di materiale
          │
          ▼
   ┌─────────────┐   walk ricorsivo, dedup per hash SHA-256
   │  INGESTION  │   filtri anti-rumore, adapter metadati della sorgente
   │             │   parser PDF/DOCX/PPTX/MD/HTML/immagini, OCR sulle scansioni
   │             │   riconoscimento formule sulle sole pagine matematiche
   │             │   chunking strutturale (mai a cavallo di una sezione)
   └──────┬──────┘   embedding locali multilingua
          ▼
   ┌─────────────┐   MAP    estrazione concetti per gruppi di chunk
   │  KNOWLEDGE  │   REDUCE dedup semantica (coseno + conferma LLM)
   │    GRAPH    │   LINK   archi di prerequisito su finestre scorrevoli
   │             │   ORDER  rottura cicli + ordinamento topologico
   └──────┬──────┘
          ▼
   ┌─────────────┐   retrieval ibrido (denso + lessicale, fusi con RRF)
   │  TEACHING   │   generazione lezione con citazioni obbligatorie
   │             │   verifica delle citazioni → punteggio di groundedness
   └──────┬──────┘
          ▼
   ┌─────────────┐   esercizi tarati sul concetto
   │   STUDENT   │   correzione con rubrica
   │    MODEL    │   Bayesian Knowledge Tracing + ripasso spaziato
   └─────────────┘
```

Il pezzo centrale è il **grafo dei prerequisiti**. Non è un indice: è un DAG in cui un arco `A → B` significa «senza A, B non si capisce». L'ordine delle lezioni è un ordinamento topologico su quel grafo, e questo garantisce per costruzione che nessun argomento venga presentato prima di ciò che presuppone — proprietà che l'eval harness verifica come test di regressione.

---

## Avvio rapido

```bash
git clone <repo> && cd professore
cp .env.example .env          # inserire ANTHROPIC_API_KEY
docker compose up -d --build
docker compose exec api python -m scripts.init_db
```

Metti il materiale in `./data/` (viene montata come `/data` nel container) e lancia la pipeline:

```bash
docker compose exec api python -m scripts.ingest \
    --path /data/AnalisiMatematica --course "Analisi 1"
```

Output tipico:

```
[1/2] Ingestione del materiale...
        files: 34
          new: 34
       chunks: 1187
        pages: 892
[2/2] Estrazione concetti e prerequisiti...
   raw_concepts: 611
       concepts: 208
          edges: 341
  cycles_broken: 4
      max_depth: 11

   Costo LLM: $0.9130

Prime lezioni in programma:
     1. [d1] Insieme dei numeri reali
     2. [d2] Estremo superiore e inferiore
     3. [d2] Successione numerica
     ...
```

Poi:

- interfaccia studente su http://localhost:8501
- API e documentazione interattiva su http://localhost:8000/docs

Senza Docker: serve un Postgres 16 con l'estensione `pgvector`, `tesseract-ocr` con i pacchetti lingua, e `pip install -r requirements.txt`.

---

## Decisioni architetturali

Le scelte sotto sono quelle che hanno alternative ragionevoli. Per ciascuna, il motivo e il prezzo pagato.

### Un solo Postgres invece di un vector DB dedicato

`pgvector` per la ricerca densa, `tsvector` per quella lessicale, tabelle relazionali per tutto il resto. Un vector store separato (Qdrant, Pinecone, Weaviate) darebbe filtri più espressivi e indici più veloci su collezioni enormi, ma introdurrebbe due sorgenti di verità da tenere sincronizzate e un secondo servizio da gestire.

A questa scala — decine di migliaia di chunk per corso — HNSW su pgvector è ampiamente sufficiente, e in cambio si ottengono transazioni ACID: se l'ingestione di un file fallisce a metà, il rollback porta via chunk ed embedding insieme, senza orfani.

### Il rumore si deduce dai dati, non si codifica

Una cartella di materiale reale non contiene solo materiale. Misurato su un
export di MIT OpenCourseWare (6.551J, 103 file): 49 pagine HTML per l'84%
navigazione ripetuta, una libreria JavaScript vendorizzata con il suo
`CONTRIBUTING.md`, 21 fra loghi e pulsanti che finivano in OCR, e `robots.txt`.
Il 29% dei chunk era spazzatura.

Il filtro più interessante è quello del boilerplate: invece di scrivere regole
per OCW, raccolgo tutte le righe di testo delle pagine HTML del corso e scarto
quelle presenti in più dell'80% delle pagine. Il template si deduce dai dati,
quindi funziona identico su un export Moodle o su pagine salvate con `wget`.
Sotto quattro pagine il filtro si disattiva da solo: la statistica non
reggerebbe, e rimuovere contenuto vero è peggio che tenere del rumore.

Risultato: 103 file → 81, 430 chunk → 319, e la quota di contenuto reale passa
dal 71% al 96%.

### Gli adapter: usare i metadati invece di reinferirli

Molte cartelle sono export di piattaforme che portano con sé titoli e
descrizioni scritti dal docente. Il sidecar di OCW per la lezione 7 dice
«Circuit Descriptions of a Real Acoustic System, Acoustic Element Values and
Physics Two Terminal Elements»: è già un elenco di concetti, ed è più
affidabile di qualunque inferenza sul PDF.

Il core non conosce nessuna piattaforma: chiede al registry se qualcuno
riconosce la cartella e, se nessuno risponde, procede senza. Aggiungere una
piattaforma significa scrivere una classe con `detect` ed `extract`.

Effetto collaterale che vale da solo: le citazioni. Senza adapter una lezione
citerebbe `static_resources/00610bbb35656bb99990aa06a6b78205_lec_7_2004.pdf`;
con l'adapter cita «Lecture 7 (2004)».

### Le formule: si sceglie quali pagine valgono il costo

L'estrazione testuale appiattisce la matematica — una frazione diventa due
righe, gli apici spariscono. Un modello vision (Nougat) legge la pagina
renderizzata e restituisce LaTeX, ma su CPU costa minuti per pagina: passarci
l'intero corso è insostenibile.

Quindi `math_density` assegna a ogni pagina un punteggio di "matematicità" con
un'euristica sui caratteri, e solo le pagine sopra soglia vanno al modello.
La soglia è calibrata su dati veri: sui 334 pagine del corso di riferimento la
densità mediana per documento è 0.018 e le lezioni più matematiche arrivano a
0.18, quindi 0.06 seleziona circa un quinto delle pagine. L'euristica non deve
essere precisa, deve essere prudente — un falso positivo costa tempo, un falso
negativo perde una formula.

Il riconoscimento è disattivato di default e, se le dipendenze mancano, la
pipeline registra un avviso e prosegue: è un miglioramento, non un requisito.

### La lingua del corso arriva fino a Postgres

`Course.language` esisteva ma non lo usava nessuno: la ricerca full-text girava
sempre con la configurazione italiana e l'OCR con `ita+eng`. Su un corso in
inglese significa stemming e stopword sbagliati — retrieval degradato senza
alcun errore visibile.

Ora la colonna `tsv` non è più GENERATED ma viene popolata in ingestione con la
configurazione della lingua del corso, e la query usa la stessa. Costo: il
codice applicativo diventa responsabile di riempirla. Beneficio: corsi in
lingue diverse convivono nello stesso database, cosa che una colonna generata
non può fare perché non può dipendere da un'altra tabella.

### Retrieval ibrido, fuso con Reciprocal Rank Fusion

La ricerca densa capisce le parafrasi ma manca i termini rari: un simbolo, un acronimo, il nome di un teorema che il modello di embedding non ha mai incontrato. La full-text di Postgres li trova esattamente ma non generalizza. Su materiale didattico — denso di notazione e nomi propri — servono entrambe.

Per fonderle, RRF invece di una somma pesata dei punteggi: distanza coseno e `ts_rank` vivono su scale incomparabili e instabili da query a query, quindi una combinazione lineare richiederebbe ricalibrazione continua. RRF usa solo la **posizione in classifica**, non il punteggio, ed è robusta senza tuning.

Sopra la fusione c'è **MMR**: senza, i primi *k* risultati sono spesso cinque riformulazioni dello stesso paragrafo, perché i libri ripetono. Per costruire una lezione servono fonti complementari.

### Embedding locali

`intfloat/multilingual-e5-base` su CPU. Costo marginale zero per pagina indicizzata, nessun dato di studio che lascia la macchina, nessuna seconda dipendenza da provider. Un modello a pagamento darebbe qualche punto di qualità in più sul retrieval; a fronte di indicizzare migliaia di pagine, non compensa.

Dettaglio non ovvio: e5 richiede i prefissi `query:` e `passage:`. Ometterli è l'errore più comune con questa famiglia di modelli e degrada il retrieval in modo silenzioso.

### Il grafo si estrae in map-reduce, non in una passata

Il materiale non entra in nessun contesto, per quanto grande. Si estraggono concetti a gruppi di chunk, poi si deduplica.

La **dedup è il passaggio critico**: lo stesso concetto emerge da capitoli diversi con nomi diversi, e senza fusione il grafo diventa una nuvola di sinonimi. La strategia è union-find su un grafo di similarità coseno: sopra 0.965 si fonde automaticamente, fra 0.90 e 0.965 decide un modello economico in batch, sotto sono concetti distinti. Solo la fascia ambigua costa una chiamata, e i confronti sono O(n²) su vettori — non su chiamate LLM.

### I cicli si rompono, non si ignorano

Un LLM che propone archi di prerequisito produce cicli: le definizioni circolari nei libri esistono davvero. Il Feedback Arc Set minimo è NP-hard, quindi si usa l'euristica greedy standard — finché esiste un ciclo, si rimuove l'arco a confidenza più bassa.

Gli archi rimossi non vengono cancellati: restano in tabella con `removed_by_cycle_break = true`. Un ciclo segnala un punto in cui il materiale si morde la coda, ed è informazione diagnostica utile allo studente quanto al sistema.

### L'ordinamento topologico ha un tie-break didattico

Kahn lascia libera la scelta fra i nodi disponibili. Qui la scelta non è arbitraria: a parità di vincoli si preferisce il concetto **più facile** (non si apre un corso dalla parte difficile), poi quello che **sblocca più concetti a valle** (massimizza il progresso), poi il nome — solo per rendere l'output deterministico, e quindi testabile.

### Le citazioni si verificano, non si sperano

Ogni lezione cita gli estratti con marcatori `[S1]`, `[S2]`. Dopo la generazione, `check_grounding` controlla che ogni marcatore punti a un estratto **realmente fornito al modello**, e calcola tre numeri: validità dei marcatori, densità di citazione, copertura delle fonti. Il punteggio composito è salvato con la lezione e mostrato all'utente con un semaforo.

Questa è la differenza fra un tutor affidabile e un generatore di testo plausibile: una fonte inventata viene rilevata, non pubblicata.

### Modello dello studente: BKT, non percentuale di risposte corrette

La media delle risposte corrette non distingue «tre errori all'inizio poi sempre giusto» da «sempre giusto poi tre errori», non tiene conto del fatto che una domanda a scelta multipla si indovina una volta su quattro, e non produce una probabilità con cui decidere se andare avanti.

BKT è un HMM a due stati con quattro parametri (`p_init`, `p_learn`, `p_slip`, `p_guess`) e risolve tutti e tre i problemi restando interpretabile. Il tasso di guess è per tipo di domanda: 0.5 per un vero/falso, 0.05 per un esercizio. Senza questa correzione, una raffica di vero/falso indovinati porta la padronanza stimata quasi a 1.

Sopra BKT c'è uno scheduler di ripasso in stile SM-2, perché sapere non basta: va mantenuto.

### Routing dei modelli

Tre modelli per tre livelli di difficoltà del compito: Sonnet per generare lezioni ed estrarre concetti, Haiku per dedup e correzione delle domande chiuse. Le risposte a scelta multipla non passano affatto dall'LLM — confrontare `"B" == "B"` in Python costa zero.

Il system prompt del professore è statico fra una lezione e l'altra, quindi viene marcato cacheabile: su un corso da duecento lezioni si paga una volta invece di duecento.

### FastAPI sincrono, job in BackgroundTasks

Gli endpoint sono definiti con `def` e non `async def`: FastAPI li esegue in threadpool, quindi il DB sincrono non blocca l'event loop, e si evita la complessità di SQLAlchemy asincrono che a questa scala non ripaga.

I job lunghi (ingestione, costruzione grafo) girano in `BackgroundTasks`, ma il loro **stato vive in tabella**, non in memoria. È il compromesso consapevole del progetto: funziona con una sola istanza, e passare a RQ o Celery significherà cambiare la riga che schedula, non il modello dati.

---

## Struttura del progetto

```
professore/
├── config.py              impostazioni da .env
├── lang.py                lingua corso -> Postgres, Tesseract
├── db.py                  engine e sessioni
├── models.py              schema (11 tabelle)
├── schemas.py             contratti API
├── ingestion/
│   ├── walker.py          scansione ricorsiva, dedup per hash
│   ├── noise.py           boilerplate, asset, icone, nomi con hash
│   ├── adapters/          metadati per piattaforma (base + mit-ocw)
│   ├── parsers.py         PDF/DOCX/PPTX/MD/HTML/immagini + OCR
│   ├── formulas.py        densità matematica + riconoscitori LaTeX
│   ├── chunker.py         chunking strutturale con tracciamento pagina
│   └── pipeline.py        orchestrazione idempotente
├── knowledge/
│   ├── embeddings.py      e5 multilingua, caricamento lazy
│   ├── extractor.py       map-reduce: estrai → dedup → collega → ordina
│   └── graph.py           DAG, rottura cicli, topological sort  ← modulo puro
├── retrieval/
│   └── hybrid.py          denso + lessicale, RRF, MMR
├── teaching/
│   ├── prompts.py         il "carattere" del professore
│   ├── lesson.py          generazione + verifica delle citazioni
│   └── practice.py        esercizi e correzione
├── student/
│   └── bkt.py             knowledge tracing + ripasso  ← modulo puro
├── llm/
│   ├── client.py          Claude: caching, retry, contabilità token
│   ├── pricing.py         listino
│   └── recorder.py        persistenza dei costi
└── api/                   FastAPI

app/streamlit_app.py       interfaccia studente (solo chiamate REST)
evals/harness.py           metriche di qualità
tests/                     47 test, nessun DB e nessuna rete
scripts/                   init_db, ingest
```

I due moduli marcati **puro** (`graph.py`, `bkt.py`) non dipendono da database né da API: contengono la logica algoritmica e sono testabili in isolamento.

---

## API

| Metodo | Endpoint | Cosa fa |
|---|---|---|
| `POST` | `/courses` | Registra un corso su una cartella |
| `POST` | `/courses/{id}/ingest` | Avvia l'ingestione (job asincrono) |
| `POST` | `/courses/{id}/build-graph` | Estrae concetti e prerequisiti |
| `GET` | `/courses/{id}/graph` | Grafo completo con statistiche |
| `GET` | `/courses/{id}/syllabus` | Sequenza delle lezioni |
| `GET` | `/courses/{id}/jobs` | Avanzamento e costo dei job |
| `POST` | `/lessons/concept/{id}` | Genera o recupera la lezione |
| `POST` | `/lessons/{id}/ask` | Domanda di approfondimento |
| `POST` | `/practice/concept/{id}/questions` | Genera esercizi |
| `POST` | `/practice/questions/{id}/answer` | Correzione e feedback |
| `GET` | `/progress/{student}/course/{course}` | Padronanza, ripassi, prossimi argomenti |
| `GET` | `/progress/costs` | Spesa aggregata per scopo |

Documentazione interattiva completa su `/docs`.

---

## Valutazione

```bash
pytest -q                                    # 47 test unitari, ~2s, offline
python -m evals.harness --course <uuid>      # metriche di qualità sul corso
```

L'harness misura sette cose:

| Metrica | Cosa cattura | Soglia |
|---|---|---|
| `citation_validity` | marcatori che puntano a fonti reali | **1.0** — sotto, il modello inventa |
| `citation_density` | paragrafi con almeno una fonte | > 0.7 |
| `source_coverage` | materiale effettivamente usato | indicativa |
| `syllabus_validity` | nessun concetto prima dei suoi prerequisiti | **1.0** — regressione sul sort |
| `lesson_depth` | lunghezza lezione / lunghezza fonti | **> 1.0** — sotto, sta riassumendo |
| `question_quality` | le domande verificano comprensione o memoria? | giudizio LLM su campione |
| `cost_per_lesson_usd` | spesa media per lezione | — |

`lesson_depth` è la metrica che tiene onesto tutto il progetto: se scende sotto 1, il sistema è tornato a comprimere il materiale invece di insegnarlo, ed è un fallimento anche se ogni altra metrica è verde.

I test unitari coprono gli algoritmi, non l'integrazione con l'LLM: ordinamento topologico e determinismo, rottura cicli sull'arco più debole, aggiornamento BKT e comportamento agli estremi, fusione RRF, rilevamento delle citazioni inventate, chunking con overlap e ricomposizione delle parole sillabate.

---

## Costi

Ordini di grandezza misurati su un corso di ~900 pagine (i valori dipendono da materiale e listino):

| Fase | Costo | Note |
|---|---|---|
| Ingestione | $0 | embedding locali |
| Costruzione del grafo | ~$0.90 | una volta per corso |
| Lezione | ~$0.03 | system prompt in cache |
| Esercitazione (5 domande) | ~$0.01 | |
| Correzione risposta aperta | ~$0.001 | Haiku |

`GET /progress/costs` mostra la ripartizione reale per scopo e modello. Ogni job ha un tetto di spesa configurabile (`MAX_JOB_COST_USD`) oltre il quale si interrompe invece di proseguire.

---

## Limiti noti

Sono limiti veri, non modestia di facciata.

- **Il riconoscimento formule è integrato ma non validato.** L'euristica di selezione è calibrata su dati veri e testata; la resa di Nougat sulle pagine selezionate no, perché il modello non è ancora mai stato eseguito.
- **Le figure sono ignorate.** Grafici e diagrammi vengono OCR-izzati come testo o persi. Un modello multimodale sulle pagine risolverebbe, a un costo diverso.
- **Un solo adapter.** Esiste solo per MIT OpenCourseWare. Moodle, Canvas e Notion hanno metadati analoghi e non sono coperti.
- **BKT stima un concetto per volta**, senza propagare l'informazione lungo il grafo: sbagliare un concetto avanzato dovrebbe abbassare la fiducia sui suoi prerequisiti, e oggi non succede.
- **I parametri BKT sono fissi**, non appresi dai dati. Con abbastanza tentativi si stimerebbero per concetto via EM.
- **Un'istanza sola.** `BackgroundTasks` non sopravvive a un riavvio: un job interrotto va rilanciato a mano (l'ingestione è idempotente, quindi riprende senza duplicare).
- **La qualità del grafo dipende dal materiale.** Su appunti frammentari i concetti estratti sono rumorosi, e nessun ordinamento salva un input incoerente.

---

## Roadmap

1. Worker esterno (RQ) e ripresa dei job interrotti
2. Validare Nougat sulle pagine selezionate e misurarne l'effetto sulle lezioni
3. Propagazione della padronanza lungo il grafo dei prerequisiti
4. Adapter per Moodle e Canvas
5. Comprensione delle figure con modello multimodale
6. Frontend React con visualizzazione interattiva del grafo
7. Stima dei parametri BKT dai dati d'uso

---

## Licenza

MIT.
