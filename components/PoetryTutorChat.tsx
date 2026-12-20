"use client";

import React, { useEffect, useRef, useState } from "react";
import { MessageCircle, Send, X } from "lucide-react";
import type { StanzaData } from "@/content/types";

interface ChatMessage {
  role: "user" | "assistant";
  content: string;
}

interface PoetryTutorChatProps {
  poemSlug: string;
  poemAuthor: string;
  stanza: StanzaData;
}

export default function PoetryTutorChat({
  poemSlug,
  poemAuthor,
  stanza,
}: PoetryTutorChatProps) {
  const [isOpen, setIsOpen] = useState(false);
  const [messages, setMessages] = useState<ChatMessage[]>([
    {
      role: "assistant",
      content: `Welcome. Ask me anything about the stanza you are reading—difficult words, imagery, rhyme scheme, or the difference between what ${poemAuthor} literally wrote and what readers interpret.`,
    },
  ]);
  const [input, setInput] = useState("");
  const [loading, setLoading] = useState(false);
  const [errorNotice, setErrorNotice] = useState<string | null>(null);
  const scrollRef = useRef<HTMLDivElement | null>(null);

  useEffect(() => {
    if (scrollRef.current) {
      scrollRef.current.scrollTop = scrollRef.current.scrollHeight;
    }
  }, [messages, loading, isOpen]);

  async function sendQuestion(questionText: string) {
    const trimmed = questionText.trim();
    if (!trimmed || loading) {
      return;
    }

    const updatedHistory: ChatMessage[] = [...messages, { role: "user", content: trimmed }];
    setMessages(updatedHistory);
    setInput("");
    setErrorNotice(null);
    setLoading(true);

    try {
      const response = await fetch("/api/chat", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({
          poemSlug,
          stanza: stanza.number,
          messages: updatedHistory.slice(-10),
        }),
      });

      const data = (await response.json()) as {
        reply?: string;
        error?: string;
        code?: string;
      };

      if (!response.ok || !data.reply) {
        setErrorNotice(
          data.error ||
            "The poetry tutor could not respond right now. Please try again in a moment."
        );
        return;
      }

      setMessages((prev) => [...prev, { role: "assistant", content: data.reply! }]);
    } catch {
      setErrorNotice("Network error while reaching /api/chat. Please check your connection.");
    } finally {
      setLoading(false);
    }
  }

  return (
    <div className="fixed right-4 bottom-24 z-30 sm:right-6 sm:bottom-6">
      {!isOpen ? (
        <button
          type="button"
          onClick={() => setIsOpen(true)}
          className="inline-flex items-center gap-2 rounded-full border border-amber-200/35 bg-slate-950/85 px-4.5 py-2.5 text-sm font-medium text-amber-100 shadow-2xl backdrop-blur-md transition hover:border-amber-200/60 hover:bg-slate-900"
        >
          <MessageCircle className="h-4 w-4 text-amber-200" />
          <span>Ask the Poem</span>
        </button>
      ) : (
        <section
          aria-label="Ask the Poem student tutor"
          className="flex h-[31rem] w-[calc(100vw-2rem)] max-w-md flex-col overflow-hidden rounded-2xl border border-slate-300/20 bg-[#0b121b]/95 text-slate-100 shadow-2xl backdrop-blur-xl"
        >
          {/* Compact header */}
          <div className="flex items-center justify-between gap-2 border-b border-slate-300/15 px-4 py-3.5">
            <div>
              <h2 className="text-base font-medium text-slate-50">Ask the Poem</h2>
              <p className="text-xs text-amber-200/85">
                Viewing Stanza {stanza.number} · {stanza.lineRange}
              </p>
            </div>
            <button
              type="button"
              onClick={() => setIsOpen(false)}
              aria-label="Minimize Ask the Poem"
              className="rounded-full p-1 text-slate-300 transition hover:bg-white/10 hover:text-white"
            >
              <X className="h-4 w-4" />
            </button>
          </div>

          {/* Conversation log */}
          <div ref={scrollRef} className="flex-1 space-y-3 overflow-y-auto px-4 py-3.5 text-sm">
            {messages.map((msg, idx) => (
              <div
                key={idx}
                className={`rounded-xl px-3.5 py-2.5 leading-relaxed whitespace-pre-wrap ${
                  msg.role === "user"
                    ? "ml-6 bg-amber-200/15 text-amber-50 ring-1 ring-amber-200/25"
                    : "mr-4 bg-slate-900/80 text-slate-100 ring-1 ring-slate-300/10"
                }`}
              >
                {msg.content}
              </div>
            ))}

            {loading && (
              <div className="mr-8 rounded-xl bg-slate-900/70 px-3.5 py-2.5 text-slate-300">
                Thinking with Stanza {stanza.number}…
              </div>
            )}

            {errorNotice && (
              <div
                role="status"
                className="rounded-xl border border-amber-300/30 bg-amber-950/35 px-3.5 py-2.5 text-xs leading-relaxed text-amber-100 sm:text-sm"
              >
                {errorNotice}
              </div>
            )}
          </div>

          {/* Suggested prompts for the active stanza */}
          <div className="flex gap-2 overflow-x-auto border-t border-slate-300/10 px-3.5 py-2.5">
            {stanza.suggestedQuestions.map((question) => (
              <button
                key={question}
                type="button"
                disabled={loading}
                onClick={() => void sendQuestion(question)}
                className="shrink-0 rounded-full border border-slate-300/15 bg-slate-900/75 px-3 py-1.5 text-xs text-slate-200 transition hover:border-amber-200/40 hover:text-amber-100 disabled:opacity-50"
              >
                {question}
              </button>
            ))}
          </div>

          {/* Input form */}
          <form
            onSubmit={(event) => {
              event.preventDefault();
              void sendQuestion(input);
            }}
            className="flex items-center gap-2 border-t border-slate-300/15 px-3.5 py-3"
          >
            <input
              type="text"
              value={input}
              onChange={(event) => setInput(event.target.value)}
              placeholder={`Ask about Stanza ${stanza.number}…`}
              disabled={loading}
              maxLength={1000}
              className="flex-1 rounded-full border border-slate-300/15 bg-slate-900/80 px-4 py-2 text-sm text-slate-100 placeholder:text-slate-400 focus:border-amber-200/45 focus:outline-none"
            />
            <button
              type="submit"
              disabled={loading || input.trim().length === 0}
              aria-label="Send question"
              className="inline-flex h-9 w-9 items-center justify-center rounded-full bg-amber-200/20 text-amber-100 transition hover:bg-amber-200/35 disabled:cursor-not-allowed disabled:opacity-40"
            >
              <Send className="h-4 w-4" />
            </button>
          </form>
        </section>
      )}
    </div>
  );
}
