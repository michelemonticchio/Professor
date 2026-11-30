import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import { createArea, createCourse, startIngestion } from "../api";
import type { AreaOut, CourseOut } from "../types";

interface Props {
  areas: AreaOut[];
  courses: CourseOut[];
  selectedCourseId: string | null;
  onSelectCourse: (id: string) => void;
  onChanged: () => void;
}

const NO_AREA = "__none__";
const WIDTH_KEY = "professore.sidebar.width";
const OPEN_KEY = "professore.sidebar.open";
const MIN_WIDTH = 220;
const MAX_WIDTH = 480;
const DEFAULT_WIDTH = 288;

function readStoredWidth(): number {
  try {
    const raw = localStorage.getItem(WIDTH_KEY);
    const n = raw ? parseInt(raw, 10) : NaN;
    return Number.isFinite(n) ? Math.min(MAX_WIDTH, Math.max(MIN_WIDTH, n)) : DEFAULT_WIDTH;
  } catch {
    return DEFAULT_WIDTH;
  }
}

function readStoredOpen(): boolean {
  try {
    return localStorage.getItem(OPEN_KEY) !== "0";
  } catch {
    return true;
  }
}

export default function Sidebar({ areas, courses, selectedCourseId, onSelectCourse, onChanged }: Props) {
  const [collapsed, setCollapsed] = useState<Set<string>>(new Set());
  const [showNewArea, setShowNewArea] = useState(false);
  const [showNewCourse, setShowNewCourse] = useState(false);
  const [width, setWidth] = useState(readStoredWidth);
  const [open, setOpen] = useState(readStoredOpen);
  const resizing = useRef(false);

  useEffect(() => {
    try {
      localStorage.setItem(WIDTH_KEY, String(width));
    } catch {
      // storage non disponibile: la larghezza resta solo per questa sessione
    }
  }, [width]);

  useEffect(() => {
    try {
      localStorage.setItem(OPEN_KEY, open ? "1" : "0");
    } catch {
      // storage non disponibile: lo stato aperto/chiuso resta solo per questa sessione
    }
  }, [open]);

  const onResizeMove = useCallback((e: MouseEvent) => {
    if (!resizing.current) return;
    setWidth(Math.min(MAX_WIDTH, Math.max(MIN_WIDTH, e.clientX)));
  }, []);

  const onResizeEnd = useCallback(() => {
    resizing.current = false;
    document.body.style.cursor = "";
    document.body.style.userSelect = "";
    window.removeEventListener("mousemove", onResizeMove);
    window.removeEventListener("mouseup", onResizeEnd);
  }, [onResizeMove]);

  function startResize() {
    resizing.current = true;
    document.body.style.cursor = "col-resize";
    document.body.style.userSelect = "none";
    window.addEventListener("mousemove", onResizeMove);
    window.addEventListener("mouseup", onResizeEnd);
  }

  const grouped = useMemo(() => {
    const byArea = new Map<string, CourseOut[]>();
    for (const c of courses) {
      const key = c.area_id ?? NO_AREA;
      if (!byArea.has(key)) byArea.set(key, []);
      byArea.get(key)!.push(c);
    }
    return byArea;
  }, [courses]);

  function toggle(key: string) {
    setCollapsed((prev) => {
      const next = new Set(prev);
      if (next.has(key)) next.delete(key);
      else next.add(key);
      return next;
    });
  }

  const groups: { key: string; name: string }[] = [
    ...areas.map((a) => ({ key: a.id, name: a.name })),
    ...(grouped.has(NO_AREA) ? [{ key: NO_AREA, name: "Senza area" }] : []),
  ];

  if (!open) {
    return (
      <div className="flex h-full w-12 flex-col items-center border-r border-ink-800 bg-ink-900 py-4">
        <button
          className="rounded-lg p-2 text-ink-300 hover:bg-ink-800 hover:text-white"
          onClick={() => setOpen(true)}
          title="Apri sidebar"
        >
          »
        </button>
      </div>
    );
  }

  return (
    <aside
      className="relative flex h-full flex-shrink-0 flex-col border-r border-ink-800 bg-ink-900"
      style={{ width }}
    >
      <div className="flex items-center justify-between px-4 py-4">
        <span className="text-lg font-semibold text-white">🎓 Professore</span>
        <button
          className="rounded p-1 text-ink-400 hover:bg-ink-800 hover:text-white"
          onClick={() => setOpen(false)}
          title="Chiudi sidebar"
        >
          «
        </button>
      </div>

      <div
        onMouseDown={startResize}
        className="absolute right-0 top-0 h-full w-1.5 cursor-col-resize hover:bg-accent-600/50"
      />

      <div className="flex-1 overflow-y-auto px-2">
        {groups.map((g) => {
          const items = grouped.get(g.key) ?? [];
          const isCollapsed = collapsed.has(g.key);
          return (
            <div key={g.key} className="mb-1">
              <button
                className="flex w-full items-center justify-between rounded-lg px-2 py-1.5 text-xs font-semibold uppercase tracking-wide text-ink-400 hover:bg-ink-800"
                onClick={() => toggle(g.key)}
              >
                <span>{g.name}</span>
                <span>{isCollapsed ? "▸" : "▾"}</span>
              </button>
              {!isCollapsed &&
                items.map((c) => (
                  <button
                    key={c.id}
                    onClick={() => onSelectCourse(c.id)}
                    className={`block w-full truncate rounded-lg px-3 py-2 text-left text-sm ${
                      c.id === selectedCourseId
                        ? "bg-accent-600 text-white"
                        : "text-ink-200 hover:bg-ink-800"
                    }`}
                  >
                    {c.name}
                  </button>
                ))}
            </div>
          );
        })}
        {courses.length === 0 && (
          <p className="px-3 py-2 text-sm text-ink-400">Nessuna materia. Creane una qui sotto.</p>
        )}
      </div>

      <div className="space-y-2 border-t border-ink-800 p-3">
        <button
          className="w-full rounded-lg border border-ink-700 px-3 py-2 text-sm text-ink-200 hover:bg-ink-800"
          onClick={() => setShowNewArea((s) => !s)}
        >
          + Area tematica
        </button>
        {showNewArea && (
          <NewAreaForm
            onCreated={() => {
              setShowNewArea(false);
              onChanged();
            }}
          />
        )}

        <button
          className="w-full rounded-lg bg-accent-600 px-3 py-2 text-sm font-medium text-white"
          onClick={() => setShowNewCourse((s) => !s)}
        >
          + Materia
        </button>
        {showNewCourse && (
          <NewCourseForm
            areas={areas}
            onCreated={(id) => {
              setShowNewCourse(false);
              onChanged();
              onSelectCourse(id);
            }}
          />
        )}
      </div>
    </aside>
  );
}

function NewAreaForm({ onCreated }: { onCreated: () => void }) {
  const [name, setName] = useState("");
  const [busy, setBusy] = useState(false);

  async function submit() {
    if (!name.trim()) return;
    setBusy(true);
    try {
      await createArea(name.trim());
      onCreated();
    } finally {
      setBusy(false);
    }
  }

  return (
    <div className="space-y-2 rounded-lg bg-ink-800 p-2">
      <input
        className="w-full rounded bg-ink-900 px-2 py-1.5 text-sm text-ink-200 outline-none"
        placeholder="Nome area (es. Matematica)"
        value={name}
        onChange={(e) => setName(e.target.value)}
      />
      <button
        className="w-full rounded bg-accent-600 py-1.5 text-sm text-white disabled:opacity-40"
        disabled={busy || !name.trim()}
        onClick={submit}
      >
        Crea area
      </button>
    </div>
  );
}

function NewCourseForm({
  areas,
  onCreated,
}: {
  areas: AreaOut[];
  onCreated: (id: string) => void;
}) {
  const [name, setName] = useState("");
  const [sourcePath, setSourcePath] = useState("/data");
  const [language, setLanguage] = useState("it");
  const [areaId, setAreaId] = useState("");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);

  async function submit() {
    if (!name.trim() || !sourcePath.trim()) return;
    setBusy(true);
    setError(null);
    try {
      const course = await createCourse({
        name: name.trim(),
        source_path: sourcePath.trim(),
        language,
        area_id: areaId || null,
      });
      await startIngestion(course.id);
      onCreated(course.id);
    } catch (e) {
      setError(e instanceof Error ? e.message : "Errore nella creazione");
    } finally {
      setBusy(false);
    }
  }

  return (
    <div className="space-y-2 rounded-lg bg-ink-800 p-2">
      <input
        className="w-full rounded bg-ink-900 px-2 py-1.5 text-sm text-ink-200 outline-none"
        placeholder="Nome materia"
        value={name}
        onChange={(e) => setName(e.target.value)}
      />
      <input
        className="w-full rounded bg-ink-900 px-2 py-1.5 text-sm text-ink-200 outline-none"
        placeholder="Cartella del materiale (es. /data/Analisi1)"
        value={sourcePath}
        onChange={(e) => setSourcePath(e.target.value)}
      />
      <div className="flex gap-2">
        <select
          className="flex-1 rounded bg-ink-900 px-2 py-1.5 text-sm text-ink-200"
          value={language}
          onChange={(e) => setLanguage(e.target.value)}
        >
          <option value="it">Italiano</option>
          <option value="en">Inglese</option>
        </select>
        <select
          className="flex-1 rounded bg-ink-900 px-2 py-1.5 text-sm text-ink-200"
          value={areaId}
          onChange={(e) => setAreaId(e.target.value)}
        >
          <option value="">Senza area</option>
          {areas.map((a) => (
            <option key={a.id} value={a.id}>
              {a.name}
            </option>
          ))}
        </select>
      </div>
      {error && <p className="text-xs text-red-400">{error}</p>}
      <button
        className="w-full rounded bg-accent-600 py-1.5 text-sm text-white disabled:opacity-40"
        disabled={busy || !name.trim() || !sourcePath.trim()}
        onClick={submit}
      >
        Crea e analizza
      </button>
    </div>
  );
}
