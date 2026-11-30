import { useEffect, useState } from "react";
import { answerQuestion, generateQuestions, getSyllabus } from "../../api";
import type { AttemptOut, ConceptOut, QuestionOut } from "../../types";

export default function EsercitazioneTab({
  courseId,
  studentId,
}: {
  courseId: string;
  studentId: string;
}) {
  const [syllabus, setSyllabus] = useState<ConceptOut[] | null>(null);
  const [conceptId, setConceptId] = useState<string>("");
  const [n, setN] = useState(5);
  const [questions, setQuestions] = useState<QuestionOut[]>([]);
  const [responses, setResponses] = useState<Record<string, string>>({});
  const [attempts, setAttempts] = useState<Record<string, AttemptOut>>({});
  const [busy, setBusy] = useState(false);

  useEffect(() => {
    getSyllabus(courseId).then((s) => {
      setSyllabus(s);
      if (s.length > 0) setConceptId(s[0].id);
    });
  }, [courseId]);

  async function generate() {
    if (!conceptId) return;
    setBusy(true);
    setQuestions([]);
    setAttempts({});
    try {
      setQuestions(await generateQuestions(conceptId, n));
    } finally {
      setBusy(false);
    }
  }

  async function submit(q: QuestionOut) {
    const response = responses[q.id];
    if (!response) return;
    const attempt = await answerQuestion(q.id, studentId, response);
    setAttempts((prev) => ({ ...prev, [q.id]: attempt }));
  }

  if (!syllabus) return <div className="p-6 text-ink-400">Caricamento...</div>;
  if (syllabus.length === 0) {
    return <div className="p-6 text-ink-400">Costruisci prima il grafo dei concetti (tab Materiale).</div>;
  }

  return (
    <div className="h-full overflow-y-auto p-6">
      <div className="mb-4 flex flex-wrap items-center gap-3">
        <select
          className="rounded bg-ink-800 px-3 py-2 text-sm text-ink-200"
          value={conceptId}
          onChange={(e) => setConceptId(e.target.value)}
        >
          {syllabus.map((c) => (
            <option key={c.id} value={c.id}>
              {(c.order_index ?? 0) + 1}. {c.name}
            </option>
          ))}
        </select>
        <label className="flex items-center gap-2 text-sm text-ink-400">
          Domande
          <input
            type="number"
            min={3}
            max={10}
            value={n}
            onChange={(e) => setN(Number(e.target.value))}
            className="w-16 rounded bg-ink-800 px-2 py-1 text-ink-200"
          />
        </label>
        <button
          className="rounded bg-accent-600 px-3 py-2 text-sm font-medium text-white disabled:opacity-40"
          disabled={busy}
          onClick={generate}
        >
          Genera esercitazione
        </button>
      </div>

      <div className="space-y-4">
        {questions.map((q, i) => {
          const attempt = attempts[q.id];
          return (
            <div key={q.id} className="rounded-lg bg-ink-800 p-4">
              <p className="mb-2 text-sm text-ink-200">
                <span className="font-medium">{i + 1}.</span> {q.prompt}{" "}
                <span className="text-ink-400">· d{q.difficulty}</span>
              </p>

              {q.kind === "scelta_multipla" && q.options ? (
                <div className="space-y-1">
                  {q.options.map((opt) => (
                    <label key={opt} className="flex items-center gap-2 text-sm text-ink-200">
                      <input
                        type="radio"
                        name={q.id}
                        checked={responses[q.id] === opt}
                        onChange={() => setResponses((r) => ({ ...r, [q.id]: opt }))}
                      />
                      {opt}
                    </label>
                  ))}
                </div>
              ) : q.kind === "vero_falso" ? (
                <div className="flex gap-4">
                  {["vero", "falso"].map((opt) => (
                    <label key={opt} className="flex items-center gap-2 text-sm text-ink-200">
                      <input
                        type="radio"
                        name={q.id}
                        checked={responses[q.id] === opt}
                        onChange={() => setResponses((r) => ({ ...r, [q.id]: opt }))}
                      />
                      {opt}
                    </label>
                  ))}
                </div>
              ) : (
                <textarea
                  className="w-full rounded bg-ink-900 p-2 text-sm text-ink-200 outline-none"
                  rows={4}
                  value={responses[q.id] ?? ""}
                  onChange={(e) => setResponses((r) => ({ ...r, [q.id]: e.target.value }))}
                />
              )}

              <button
                className="mt-2 rounded border border-ink-700 px-3 py-1.5 text-xs text-ink-200 disabled:opacity-40"
                disabled={!responses[q.id]}
                onClick={() => submit(q)}
              >
                Correggi
              </button>

              {attempt && (
                <div
                  className={`mt-2 rounded p-2 text-sm ${
                    attempt.correct ? "bg-green-950 text-green-300" : "bg-yellow-950 text-yellow-300"
                  }`}
                >
                  <p className="mb-1 font-medium">Punteggio {Math.round(attempt.score * 100)}%</p>
                  <p>{attempt.feedback}</p>
                  {attempt.misconceptions.length > 0 && (
                    <p className="mt-1 text-xs text-ink-400">
                      Da rivedere: {attempt.misconceptions.join(", ")}
                    </p>
                  )}
                </div>
              )}
            </div>
          );
        })}
      </div>
    </div>
  );
}
