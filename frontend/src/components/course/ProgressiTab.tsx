import { useEffect, useState } from "react";
import type { ReactNode } from "react";
import { getCosts, getProgress, getSyllabus } from "../../api";
import type { CostsOut, ProgressOut } from "../../types";

export default function ProgressiTab({
  courseId,
  studentId,
}: {
  courseId: string;
  studentId: string;
}) {
  const [progress, setProgress] = useState<ProgressOut | null>(null);
  const [names, setNames] = useState<Record<string, string>>({});
  const [costs, setCosts] = useState<CostsOut | null>(null);
  const [showCosts, setShowCosts] = useState(false);

  useEffect(() => {
    setProgress(null);
    getProgress(studentId, courseId).then(setProgress);
    getSyllabus(courseId).then((s) => {
      setNames(Object.fromEntries(s.map((c) => [c.id, c.name])));
    });
  }, [courseId, studentId]);

  if (!progress) return <div className="p-6 text-ink-400">Caricamento...</div>;
  const p = progress.progress;

  return (
    <div className="h-full overflow-y-auto p-6">
      <div className="mb-4 grid grid-cols-4 gap-3">
        <Metric label="Concetti totali" value={p.concepts_total} />
        <Metric label="Acquisiti" value={p.concepts_mastered} />
        <Metric label="Iniziati" value={p.concepts_started} />
        <Metric label="Padronanza media" value={`${Math.round(p.average_mastery * 100)}%`} />
      </div>

      {progress.review.length > 0 && (
        <Section title="Da ripassare oggi">
          <Table
            rows={progress.review.map((r) => ({
              materia: names[r.concept_id] ?? r.concept_id,
              padronanza: `${Math.round(r.p_known * 100)}%`,
              scadenza: r.next_review ? new Date(r.next_review).toLocaleDateString() : "—",
            }))}
          />
        </Section>
      )}

      <Section title="Prossimi argomenti sbloccati">
        <Table
          rows={progress.up_next.map((u) => ({
            argomento: u.name,
            padronanza: `${Math.round(u.p_known * 100)}%`,
          }))}
        />
      </Section>

      {progress.blocked.length > 0 && (
        <details className="mb-4 rounded-lg bg-ink-800 p-3">
          <summary className="cursor-pointer text-sm text-ink-200">
            Bloccati da prerequisiti mancanti
          </summary>
          <div className="mt-2">
            <Table
              rows={progress.blocked.map((b) => ({
                argomento: b.name,
                prerequisiti_mancanti: b.missing_prerequisites.length,
              }))}
            />
          </div>
        </details>
      )}

      {progress.detail && progress.detail.length > 0 && (
        <Section title="Dettaglio per concetto">
          <Table
            rows={progress.detail.map((d) => ({
              concetto: d.name,
              padronanza: `${Math.round(d.p_known * 100)}%`,
              tentativi: d.attempts,
              corrette: d.correct,
            }))}
          />
        </Section>
      )}

      <button
        className="rounded border border-ink-700 px-3 py-1.5 text-sm text-ink-200"
        onClick={() => {
          setShowCosts((s) => !s);
          if (!costs) getCosts().then(setCosts);
        }}
      >
        {showCosts ? "Nascondi costi LLM" : "Costi LLM"}
      </button>
      {showCosts && costs && (
        <div className="mt-2 rounded-lg bg-ink-800 p-3 text-sm">
          <p className="mb-2 font-medium text-white">Totale: ${costs.total_usd.toFixed(4)}</p>
          <Table
            rows={costs.by_purpose.map((r) => ({
              scopo: r.purpose,
              modello: r.model,
              chiamate: r.calls,
              costo: `$${r.cost_usd.toFixed(4)}`,
            }))}
          />
        </div>
      )}
    </div>
  );
}

function Metric({ label, value }: { label: string; value: string | number }) {
  return (
    <div className="rounded-lg bg-ink-800 p-3 text-center">
      <div className="text-lg font-semibold text-white">{value}</div>
      <div className="text-xs text-ink-400">{label}</div>
    </div>
  );
}

function Section({ title, children }: { title: string; children: ReactNode }) {
  return (
    <div className="mb-4">
      <h2 className="mb-2 text-sm font-semibold text-white">{title}</h2>
      {children}
    </div>
  );
}

function Table({ rows }: { rows: Record<string, unknown>[] }) {
  if (rows.length === 0) return <p className="text-sm text-ink-400">Nessun dato.</p>;
  const cols = Object.keys(rows[0]);
  return (
    <table className="w-full border-collapse text-sm">
      <thead>
        <tr>
          {cols.map((c) => (
            <th key={c} className="border-b border-ink-700 px-2 py-1 text-left text-ink-400">
              {c.replace(/_/g, " ")}
            </th>
          ))}
        </tr>
      </thead>
      <tbody>
        {rows.map((r, i) => (
          <tr key={i}>
            {cols.map((c) => (
              <td key={c} className="border-b border-ink-800 px-2 py-1 text-ink-200">
                {String(r[c])}
              </td>
            ))}
          </tr>
        ))}
      </tbody>
    </table>
  );
}
