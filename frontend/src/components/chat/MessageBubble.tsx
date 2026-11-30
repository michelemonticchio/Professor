import { useState } from "react";
import Markdown from "../Markdown";
import type { Citation } from "../../types";

interface Props {
  role: "user" | "assistant";
  content: string;
  citations?: Citation[];
  pending?: boolean;
}

export default function MessageBubble({ role, content, citations, pending }: Props) {
  const [showSources, setShowSources] = useState(false);
  const isUser = role === "user";

  return (
    <div className={`flex ${isUser ? "justify-end" : "justify-start"}`}>
      <div
        className={`max-w-[75ch] rounded-2xl px-4 py-3 ${
          isUser ? "bg-accent-600 text-white" : "bg-ink-800 text-ink-200"
        }`}
      >
        {pending ? (
          <span className="inline-flex gap-1">
            <span className="h-2 w-2 animate-bounce rounded-full bg-ink-400 [animation-delay:-0.2s]" />
            <span className="h-2 w-2 animate-bounce rounded-full bg-ink-400 [animation-delay:-0.1s]" />
            <span className="h-2 w-2 animate-bounce rounded-full bg-ink-400" />
          </span>
        ) : isUser ? (
          <p className="whitespace-pre-wrap text-[15px] leading-6">{content}</p>
        ) : (
          <Markdown>{content}</Markdown>
        )}

        {!!citations?.length && (
          <div className="mt-2 border-t border-ink-700 pt-2 text-xs">
            <button
              className="text-accent-400 hover:underline"
              onClick={() => setShowSources((s) => !s)}
            >
              {showSources ? "Nascondi fonti" : `Fonti (${citations.length})`}
            </button>
            {showSources && (
              <ul className="mt-1 space-y-0.5 text-ink-400">
                {citations.map((c) => (
                  <li key={c.marker}>
                    [{c.marker}] {c.source}
                  </li>
                ))}
              </ul>
            )}
          </div>
        )}
      </div>
    </div>
  );
}
