import { useEffect, useState } from "react";
import { getGraph } from "../../api";
import type { GraphOut } from "../../types";

export default function ProgrammaTab({
  courseId,
  onOpenLesson,
}: {
  courseId: string;
  onOpenLesson: (conceptId: string) => void;
}) {
  const [graph, setGraph] = useState<GraphOut | null>(null);
  const [open, setOpen] = useState<string | null>(null);

  useEffect(() => {
    setGraph(null);
    getGraph(courseId).then(setGraph);
  }, [courseId]);

  if (!graph) return <div className="p-6 text-ink-400">Caricamento...</div>;

  if (graph.concepts.length === 0) {
    return <div className="p-6 text-ink-400">Grafo non ancora costruito per questa materia.</div>;
  }

  const ordered = graph.concepts.filter((c) => c.order_index !== null);
  const stats = graph.stats as Record<string, number | string>;

  return (
    <div className="h-full overflow-y-auto p-6">
      <div className="mb-4 grid grid-cols-5 gap-3">
        {["concepts", "edges", "max_depth", "cycles_broken", "components"].map((key) => (
          <div key={key} className="rounded-lg bg-ink-800 p-3 text-center">
            <div className="text-lg font-semibold text-white">{stats[key] ?? "—"}</div>
            <div className="text-xs text-ink-400">{key}</div>
          </div>
        ))}
      </div>

      <p className="mb-3 text-sm text-ink-400">
        L'ordine è prodotto da un ordinamento topologico sul grafo dei prerequisiti: nessun concetto
        compare prima di ciò che presuppone.
      </p>

      <ul className="space-y-2">
        {ordered.map((c) => (
          <li key={c.id} className="rounded-lg bg-ink-800 p-3">
            <button
              className="flex w-full items-center justify-between text-left"
              onClick={() => setOpen(open === c.id ? null : c.id)}
            >
              <span className="text-sm text-ink-200">
                {(c.order_index ?? 0) + 1}. {c.name}{" "}
                <span className="text-ink-400">
                  · d{c.difficulty} · liv.{c.depth}
                </span>
              </span>
              <span className="text-ink-400">{open === c.id ? "▾" : "▸"}</span>
            </button>
            {open === c.id && (
              <div className="mt-2 border-t border-ink-700 pt-2">
                <p className="mb-2 text-sm text-ink-400">{c.summary}</p>
                <button
                  className="rounded bg-accent-600 px-3 py-1.5 text-xs font-medium text-white"
                  onClick={() => onOpenLesson(c.id)}
                >
                  Tieni la lezione
                </button>
              </div>
            )}
          </li>
        ))}
      </ul>
    </div>
  );
}
