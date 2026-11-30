import { useEffect, useState } from "react";
import { listJobs, startGraph, startIngestion } from "../../api";
import type { CourseOut, JobOut } from "../../types";

export default function MaterialeTab({ course }: { course: CourseOut }) {
  const [jobs, setJobs] = useState<JobOut[]>([]);

  useEffect(() => {
    let active = true;
    async function poll() {
      const data = await listJobs(course.id);
      if (active) setJobs(data);
    }
    poll();
    const interval = setInterval(poll, 4000);
    return () => {
      active = false;
      clearInterval(interval);
    };
  }, [course.id]);

  const ingestion = (course.stats as Record<string, Record<string, number>>)?.ingestion;

  return (
    <div className="h-full overflow-y-auto p-6">
      <h2 className="mb-2 text-sm font-semibold text-white">Stato dell'elaborazione</h2>
      <div className="mb-4 space-y-2">
        {jobs.slice(0, 5).map((j) => (
          <div key={j.id} className="flex items-center gap-3 rounded-lg bg-ink-800 p-3 text-sm">
            <span className="w-28 font-medium text-ink-200">{j.kind}</span>
            <span className="w-24 text-ink-400">{j.status}</span>
            <div className="flex-1">
              {j.total ? (
                <div className="h-1.5 rounded bg-ink-700">
                  <div
                    className="h-1.5 rounded bg-accent-500"
                    style={{ width: `${Math.min(100, (j.progress / j.total) * 100)}%` }}
                  />
                </div>
              ) : (
                <span className="text-xs text-ink-400">{j.message.slice(0, 120)}</span>
              )}
            </div>
            <span className="w-16 text-right text-xs text-ink-400">${j.cost_usd.toFixed(3)}</span>
          </div>
        ))}
        {jobs.length === 0 && <p className="text-sm text-ink-400">Nessun job per questa materia.</p>}
      </div>

      {ingestion && (
        <div className="mb-4 grid grid-cols-5 gap-3">
          {["files", "new", "chunks", "pages", "failed"].map((key) => (
            <div key={key} className="rounded-lg bg-ink-800 p-3 text-center">
              <div className="text-lg font-semibold text-white">{ingestion[key] ?? 0}</div>
              <div className="text-xs text-ink-400">{key}</div>
            </div>
          ))}
        </div>
      )}

      <div className="flex gap-3">
        <button
          className="flex-1 rounded border border-ink-700 px-3 py-2 text-sm text-ink-200"
          onClick={() => startIngestion(course.id).then(() => listJobs(course.id).then(setJobs))}
        >
          Re-ingerisci materiale
        </button>
        <button
          className="flex-1 rounded bg-accent-600 px-3 py-2 text-sm font-medium text-white"
          onClick={() => startGraph(course.id).then(() => listJobs(course.id).then(setJobs))}
        >
          Costruisci il grafo dei concetti
        </button>
      </div>
    </div>
  );
}
