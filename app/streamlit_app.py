"""Interfaccia dello studente.

Volutamente sottile: parla solo con l'API REST, nessuna logica di dominio qui.
Quando arriverà il frontend React sostituirà questo file senza toccare il resto.
"""
from __future__ import annotations

import os

import requests
import streamlit as st

API = os.environ.get("API_BASE", "http://localhost:8000")

st.set_page_config(page_title="Professore", page_icon="🎓", layout="wide")


def api(method: str, path: str, **kw):
    r = requests.request(method, f"{API}{path}", timeout=600, **kw)
    if not r.ok:
        st.error(f"{r.status_code} — {r.text[:400]}")
        st.stop()
    return r.json()


@st.cache_data(ttl=10)
def get_courses():
    return api("GET", "/courses")


def ensure_student() -> str:
    if "student_id" not in st.session_state:
        st.session_state.student_id = api(
            "POST", "/practice/students", json={"name": "studente"}
        )["id"]
    return st.session_state.student_id


# ---------------------------------------------------------------- sidebar
st.sidebar.title("🎓 Professore")
courses = get_courses()

with st.sidebar.expander("Nuovo corso"):
    name = st.text_input("Nome del corso")
    path = st.text_input("Cartella del materiale", value="/data")
    if st.button("Crea e analizza", use_container_width=True) and name and path:
        course = api("POST", "/courses", json={"name": name, "source_path": path})
        api("POST", f"/courses/{course['id']}/ingest")
        st.cache_data.clear()
        st.success("Ingestione avviata. Segui l'avanzamento nella scheda Materiale.")
        st.rerun()

if not courses:
    st.info("Nessun corso. Creane uno dalla barra laterale indicando la cartella del materiale.")
    st.stop()

labels = {f"{c['name']}  ·  {c['status']}": c for c in courses}
selected = labels[st.sidebar.selectbox("Corso", list(labels))]
course_id = selected["id"]
student_id = ensure_student()

tab_material, tab_plan, tab_lesson, tab_practice, tab_progress = st.tabs(
    ["Materiale", "Programma", "Lezione", "Esercitazione", "Progressi"]
)

# ---------------------------------------------------------------- materiale
with tab_material:
    st.subheader("Stato dell'elaborazione")
    jobs = api("GET", f"/courses/{course_id}/jobs")
    for j in jobs[:5]:
        cols = st.columns([2, 1, 4, 1])
        cols[0].write(f"**{j['kind']}**")
        cols[1].write(j["status"])
        if j["total"]:
            cols[2].progress(min(1.0, j["progress"] / j["total"]), text=j["message"][:90])
        else:
            cols[2].caption(j["message"][:120])
        cols[3].caption(f"${j['cost_usd']:.3f}")

    st.divider()
    ing = (selected.get("stats") or {}).get("ingestion")
    if ing:
        c = st.columns(5)
        for col, key in zip(c, ["files", "new", "chunks", "pages", "failed"], strict=False):
            col.metric(key, ing.get(key, 0))

    col1, col2 = st.columns(2)
    if col1.button("Re-ingerisci materiale", use_container_width=True):
        api("POST", f"/courses/{course_id}/ingest")
        st.rerun()
    if col2.button("Costruisci il grafo dei concetti", type="primary", use_container_width=True):
        api("POST", f"/courses/{course_id}/build-graph")
        st.rerun()

# ---------------------------------------------------------------- programma
with tab_plan:
    graph = api("GET", f"/courses/{course_id}/graph")
    if not graph["concepts"]:
        st.info("Grafo non ancora costruito.")
    else:
        s = graph["stats"]
        cols = st.columns(5)
        for col, key in zip(cols, ["concepts", "edges", "max_depth", "cycles_broken", "components"], strict=False):
            col.metric(key, s.get(key, "—"))

        st.caption(
            "L'ordine sotto è prodotto da un ordinamento topologico sul grafo dei "
            "prerequisiti: nessun concetto compare prima di ciò che presuppone."
        )
        for c in graph["concepts"]:
            if c["order_index"] is None:
                continue
            with st.expander(f"{c['order_index'] + 1}. {c['name']}  ·  d{c['difficulty']} · liv.{c['depth']}"):
                st.write(c["summary"])
                if st.button("Tieni la lezione", key=f"go-{c['id']}"):
                    st.session_state.concept_id = c["id"]
                    st.rerun()

# ---------------------------------------------------------------- lezione
with tab_lesson:
    syllabus = api("GET", f"/courses/{course_id}/syllabus")
    if not syllabus:
        st.info("Costruisci prima il grafo dei concetti.")
    else:
        names = {f"{c['order_index'] + 1}. {c['name']}": c["id"] for c in syllabus}
        default = 0
        if "concept_id" in st.session_state:
            ids = list(names.values())
            if st.session_state.concept_id in ids:
                default = ids.index(st.session_state.concept_id)
        chosen = st.selectbox("Argomento", list(names), index=default)
        concept_id = names[chosen]

        c1, c2 = st.columns([1, 1])
        if c1.button("Genera / apri la lezione", type="primary", use_container_width=True):
            st.session_state.lesson = api("POST", f"/lessons/concept/{concept_id}")
        if c2.button("Rigenera", use_container_width=True):
            st.session_state.lesson = api("POST", f"/lessons/concept/{concept_id}?regenerate=true")

        lesson = st.session_state.get("lesson")
        if lesson:
            g = lesson.get("groundedness")
            if g is not None:
                colour = "🟢" if g >= 0.8 else ("🟡" if g >= 0.6 else "🔴")
                st.caption(f"{colour} Ancoraggio alle fonti: {g:.0%} — {len(lesson['citations'])} estratti usati")
            st.markdown(lesson["body_md"])

            with st.expander("Fonti citate"):
                for cit in lesson["citations"]:
                    st.caption(f"[{cit['marker']}] {cit['source']}")

            st.divider()
            q = st.text_input("Chiedi un chiarimento al professore")
            if st.button("Chiedi") and q:
                with st.spinner("Il professore sta rispondendo..."):
                    reply = api("POST", f"/lessons/{lesson['id']}/ask", json={"question": q, "history": []})
                st.markdown(reply["answer"])

# ---------------------------------------------------------------- pratica
with tab_practice:
    syllabus = api("GET", f"/courses/{course_id}/syllabus")
    if not syllabus:
        st.info("Costruisci prima il grafo dei concetti.")
    else:
        names = {f"{c['order_index'] + 1}. {c['name']}": c["id"] for c in syllabus}
        chosen = st.selectbox("Argomento su cui esercitarsi", list(names), key="prac")
        concept_id = names[chosen]
        n = st.slider("Numero di domande", 3, 10, 5)

        if st.button("Genera esercitazione", type="primary"):
            st.session_state.questions = api(
                "POST", f"/practice/concept/{concept_id}/questions?n={n}"
            )

        for i, q in enumerate(st.session_state.get("questions", [])):
            st.markdown(f"**{i + 1}. {q['prompt']}**  ·  _d{q['difficulty']}_")
            key = f"ans-{q['id']}"
            if q["kind"] == "scelta_multipla" and q["options"]:
                resp = st.radio("", q["options"], key=key, index=None, label_visibility="collapsed")
            elif q["kind"] == "vero_falso":
                resp = st.radio("", ["vero", "falso"], key=key, index=None, horizontal=True,
                                label_visibility="collapsed")
            else:
                resp = st.text_area("", key=key, label_visibility="collapsed", height=120)

            if st.button("Correggi", key=f"sub-{q['id']}") and resp:
                with st.spinner("Correzione in corso..."):
                    att = api("POST", f"/practice/questions/{q['id']}/answer",
                              json={"student_id": student_id, "response": str(resp)})
                (st.success if att["correct"] else st.warning)(f"Punteggio {att['score']:.0%}")
                st.markdown(att["feedback"])
                if att["misconceptions"]:
                    st.caption("Da rivedere: " + ", ".join(att["misconceptions"]))
            st.divider()

# ---------------------------------------------------------------- progressi
with tab_progress:
    prog = api("GET", f"/progress/{student_id}/course/{course_id}")
    p = prog["progress"]
    cols = st.columns(4)
    cols[0].metric("Concetti totali", p["concepts_total"])
    cols[1].metric("Acquisiti", p["concepts_mastered"])
    cols[2].metric("Iniziati", p["concepts_started"])
    cols[3].metric("Padronanza media", f"{p['average_mastery']:.0%}")

    if prog["review"]:
        st.subheader("Da ripassare oggi")
        st.dataframe(prog["review"], use_container_width=True)

    st.subheader("Prossimi argomenti sbloccati")
    st.dataframe(prog["up_next"], use_container_width=True)

    if prog["blocked"]:
        with st.expander("Bloccati da prerequisiti mancanti"):
            st.dataframe(prog["blocked"], use_container_width=True)

    if prog.get("detail"):
        st.subheader("Dettaglio per concetto")
        st.dataframe(prog["detail"], use_container_width=True)

    with st.expander("Costi LLM"):
        st.json(api("GET", "/progress/costs"))
