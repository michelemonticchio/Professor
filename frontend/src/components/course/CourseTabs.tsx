import { useState } from "react";
import ChatView from "../chat/ChatView";
import type { CourseOut } from "../../types";
import EsercitazioneTab from "./EsercitazioneTab";
import LezioneTab from "./LezioneTab";
import MaterialeTab from "./MaterialeTab";
import ProgrammaTab from "./ProgrammaTab";
import ProgressiTab from "./ProgressiTab";

type Tab = "chat" | "programma" | "lezione" | "esercitazione" | "progressi" | "materiale";

const TABS: { key: Tab; label: string }[] = [
  { key: "chat", label: "Chat" },
  { key: "programma", label: "Programma" },
  { key: "lezione", label: "Lezione" },
  { key: "esercitazione", label: "Esercitazione" },
  { key: "progressi", label: "Progressi" },
  { key: "materiale", label: "Materiale" },
];

export default function CourseTabs({ course, studentId }: { course: CourseOut; studentId: string }) {
  const [tab, setTab] = useState<Tab>("chat");
  const [conceptId, setConceptId] = useState<string | null>(null);

  function goToLesson(id: string) {
    setConceptId(id);
    setTab("lezione");
  }

  return (
    <div className="flex h-full flex-1 flex-col">
      <header className="flex items-center justify-between border-b border-ink-800 px-6 py-3">
        <div>
          <h1 className="text-base font-semibold text-white">{course.name}</h1>
          <p className="text-xs text-ink-400">{course.status}</p>
        </div>
        <nav className="flex gap-1">
          {TABS.map((t) => (
            <button
              key={t.key}
              onClick={() => setTab(t.key)}
              className={`rounded-lg px-3 py-1.5 text-sm ${
                tab === t.key ? "bg-accent-600 text-white" : "text-ink-400 hover:bg-ink-800"
              }`}
            >
              {t.label}
            </button>
          ))}
        </nav>
      </header>

      <div className="flex-1 overflow-hidden">
        {tab === "chat" && <ChatView courseId={course.id} courseName={course.name} studentId={studentId} />}
        {tab === "programma" && <ProgrammaTab courseId={course.id} onOpenLesson={goToLesson} />}
        {tab === "lezione" && (
          <LezioneTab courseId={course.id} conceptId={conceptId} onConceptChange={setConceptId} />
        )}
        {tab === "esercitazione" && <EsercitazioneTab courseId={course.id} studentId={studentId} />}
        {tab === "progressi" && <ProgressiTab courseId={course.id} studentId={studentId} />}
        {tab === "materiale" && <MaterialeTab course={course} />}
      </div>
    </div>
  );
}
