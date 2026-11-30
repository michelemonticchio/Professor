import { useEffect, useState } from "react";
import { createLesson, getSyllabus } from "../../api";
import type { ConceptOut, LessonOut } from "../../types";
import Markdown from "../Markdown";

export default function LezioneTab({
  courseId,
  conceptId,
  onConceptChange,
}: {
  courseId: string;
  conceptId: string | null;
  onConceptChange: (id: string) => void;
}) {
  const [syllabus, setSyllabus] = useState<ConceptOut[] | null>(null);
  const [lesson, setLesson] = useState<LessonOut | null>(null);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    getSyllabus(courseId).then(setSyllabus);
  }, [courseId]);

  useEffect(() => {
    setLesson(null);
  }, [conceptId]);

  const current = conceptId ?? syllabus?.[0]?.id ?? null;

  async function generate(regenerate: boolean) {
    if (!current) return;
    setBusy(true);
    setError(null);
    try {
      setLesson(await createLesson(current, regenerate));
    } catch (e) {
      setError(e instanceof Error ? e.message : "Errore nella generazione");
    } finally {
      setBusy(false);
    }
  }

  if (!syllabus) return <div className="p-6 text-ink-400">Caricamento...</div>;
  if (syllabus.length === 0) {
    return <div className="p-6 text-ink-400">Costruisci prima il grafo dei concetti (tab Materiale).</div>;
  }

  const groundColor =
    lesson?.groundedness == null
      ? ""
      : lesson.groundedness >= 0.8
        ? "text-green-400"
        : lesson.groundedness >= 0.6
          ? "text-yellow-400"
          : "text-red-400";

  return (
    <div className="h-full overflow-y-auto p-6">
      <div className="mb-4 flex flex-wrap items-center gap-3">
        <select
          className="rounded bg-ink-800 px-3 py-2 text-sm text-ink-200"
          value={current ?? ""}
          onChange={(e) => onConceptChange(e.target.value)}
        >
          {syllabus.map((c) => (
            <option key={c.id} value={c.id}>
              {(c.order_index ?? 0) + 1}. {c.name}
            </option>
          ))}
        </select>
        <button
          className="rounded bg-accent-600 px-3 py-2 text-sm font-medium text-white disabled:opacity-40"
          disabled={busy}
          onClick={() => generate(false)}
        >
          Genera / apri la lezione
        </button>
        <button
          className="rounded border border-ink-700 px-3 py-2 text-sm text-ink-200 disabled:opacity-40"
          disabled={busy}
          onClick={() => generate(true)}
        >
          Rigenera
        </button>
      </div>

      {error && <p className="mb-3 text-sm text-red-400">{error}</p>}
      {busy && <p className="text-ink-400">Il professore sta preparando la lezione...</p>}

      {lesson && (
        <div>
          {lesson.groundedness != null && (
            <p className={`mb-3 text-xs ${groundColor}`}>
              Ancoraggio alle fonti: {Math.round(lesson.groundedness * 100)}% — {lesson.citations.length}{" "}
              estratti usati
            </p>
          )}
          <Markdown>{lesson.body_md}</Markdown>

          {lesson.citations.length > 0 && (
            <details className="mt-4 rounded-lg bg-ink-800 p-3 text-sm">
              <summary className="cursor-pointer text-ink-200">Fonti citate</summary>
              <ul className="mt-2 space-y-1 text-ink-400">
                {lesson.citations.map((c) => (
                  <li key={c.marker}>
                    [{c.marker}] {c.source}
                  </li>
                ))}
              </ul>
            </details>
          )}
        </div>
      )}
    </div>
  );
}
