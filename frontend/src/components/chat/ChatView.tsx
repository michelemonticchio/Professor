import { useEffect, useRef, useState } from "react";
import { ApiError, getChat, sendChat } from "../../api";
import type { ChatMessageOut } from "../../types";
import MessageBubble from "./MessageBubble";

interface Props {
  courseId: string;
  courseName: string;
  studentId: string;
}

export default function ChatView({ courseId, courseName, studentId }: Props) {
  const [messages, setMessages] = useState<ChatMessageOut[]>([]);
  const [draft, setDraft] = useState("");
  const [sending, setSending] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [loaded, setLoaded] = useState(false);
  const bottomRef = useRef<HTMLDivElement>(null);

  useEffect(() => {
    setLoaded(false);
    setMessages([]);
    getChat(courseId, studentId)
      .then(setMessages)
      .finally(() => setLoaded(true));
  }, [courseId, studentId]);

  useEffect(() => {
    bottomRef.current?.scrollIntoView({ behavior: "smooth" });
  }, [messages, sending]);

  async function handleSend() {
    const text = draft.trim();
    if (!text || sending) return;
    setError(null);
    setDraft("");
    setSending(true);
    const optimistic: ChatMessageOut = {
      id: `local-${Date.now()}`,
      role: "user",
      content: text,
      citations: [],
      created_at: new Date().toISOString(),
    };
    setMessages((prev) => [...prev, optimistic]);
    try {
      const reply = await sendChat(courseId, studentId, text);
      setMessages((prev) => [...prev, reply]);
    } catch (e) {
      setError(e instanceof ApiError ? e.message : "Errore di rete");
    } finally {
      setSending(false);
    }
  }

  return (
    <div className="flex h-full flex-col">
      <div className="flex-1 overflow-y-auto px-6 py-4">
        {loaded && messages.length === 0 && (
          <div className="mx-auto mt-16 max-w-md text-center text-ink-400">
            <p className="text-lg text-ink-200">Chat di «{courseName}»</p>
            <p className="mt-1 text-sm">
              Fai una domanda su questa materia: il professore risponde basandosi sul materiale del
              corso.
            </p>
          </div>
        )}
        <div className="flex flex-col gap-3">
          {messages.map((m) => (
            <MessageBubble key={m.id} role={m.role} content={m.content} citations={m.citations} />
          ))}
          {sending && <MessageBubble role="assistant" content="" pending />}
        </div>
        <div ref={bottomRef} />
      </div>

      {error && <div className="px-6 pb-2 text-sm text-red-400">{error}</div>}

      <div className="border-t border-ink-800 p-4">
        <div className="flex items-end gap-2 rounded-xl bg-ink-800 p-2">
          <textarea
            className="max-h-40 flex-1 resize-none bg-transparent px-2 py-1.5 text-[15px] text-ink-200 outline-none placeholder:text-ink-400"
            rows={1}
            placeholder="Scrivi al professore..."
            value={draft}
            onChange={(e) => setDraft(e.target.value)}
            onKeyDown={(e) => {
              if (e.key === "Enter" && !e.shiftKey) {
                e.preventDefault();
                handleSend();
              }
            }}
          />
          <button
            className="rounded-lg bg-accent-600 px-4 py-2 text-sm font-medium text-white disabled:opacity-40"
            disabled={sending || !draft.trim()}
            onClick={handleSend}
          >
            Invia
          </button>
        </div>
      </div>
    </div>
  );
}
