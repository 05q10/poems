"use client";

import React, { useEffect, useRef, useState } from "react";
import { MessageCircle, Send, X } from "lucide-react";
import type { StanzaData } from "@/content/types";

interface ChatMessage {
  role: "user" | "assistant";
  content: string;
}

const INLINE_TOKEN_RE = /(\*\*\*[^*]+\*\*\*|\*\*[^*]+\*\*|\*[^*\n]+\*|`[^`\n]+`)/g;

function renderInlineMarkdown(text: string, keyPrefix: string): React.ReactNode[] {
  const parts: React.ReactNode[] = [];
  let lastIndex = 0;

  for (const match of text.matchAll(INLINE_TOKEN_RE)) {
    const idx = match.index ?? 0;
    if (idx > lastIndex) {
      parts.push(text.slice(lastIndex, idx));
    }

    const token = match[0];
    const tokenKey = `${keyPrefix}-${idx}`;
    if (token.startsWith("***") && token.endsWith("***") && token.length > 6) {
      parts.push(
        <strong key={tokenKey} className="font-semibold italic text-amber-100">
          {token.slice(3, -3)}
        </strong>
      );
    } else if (token.startsWith("**") && token.endsWith("**") && token.length > 4) {
      parts.push(
        <strong key={tokenKey} className="font-semibold text-amber-100">
          {renderInlineMarkdown(token.slice(2, -2), `${tokenKey}-b`)}
        </strong>
      );
    } else if (token.startsWith("*") && token.endsWith("*") && token.length > 2) {
      parts.push(
        <em key={tokenKey} className="italic text-slate-50">
          {token.slice(1, -1)}
        </em>
      );
    } else if (token.startsWith("`") && token.endsWith("`") && token.length > 2) {
      parts.push(
        <code
          key={tokenKey}
          className="rounded bg-slate-800/90 px-1 py-0.5 font-mono text-xs text-amber-100"
        >
          {token.slice(1, -1)}
        </code>
      );
    } else {
      parts.push(token);
    }

    lastIndex = idx + token.length;
  }

  if (lastIndex < text.length) {
    parts.push(text.slice(lastIndex));
  }

  return parts.length > 0 ? parts : [text];
}

function renderFormattedAssistantMessage(content: string): React.ReactNode {
  const lines = content.replace(/\r\n/g, "\n").split("\n");
  const blocks: React.ReactNode[] = [];
  let i = 0;

  while (i < lines.length) {
    const line = lines[i];
    if (!line.trim()) {
      i += 1;
      continue;
    }

    // Heading (#, ##, ###)
    const headingMatch = line.match(/^\s{0,3}(#{1,3})\s+(.+)$/);
    if (headingMatch) {
      blocks.push(
        <h3 key={`h-${i}`} className="font-semibold text-amber-100">
          {renderInlineMarkdown(headingMatch[2].trim(), `h-${i}`)}
        </h3>
      );
      i += 1;
      continue;
    }

    // Blockquote (> ...)
    if (/^\s*>\s?/.test(line)) {
      const quoteLines: string[] = [];
      const start = i;
      while (i < lines.length && /^\s*>\s?/.test(lines[i])) {
        quoteLines.push(lines[i].replace(/^\s*>\s?/, ""));
        i += 1;
      }
      blocks.push(
        <blockquote
          key={`q-${start}`}
          className="rounded-r-lg border-l-2 border-amber-300/60 bg-amber-200/5 py-1.5 pr-2.5 pl-3 text-amber-50/95"
        >
          {quoteLines.map((qLine, qIdx) => (
            <p key={`q-${start}-${qIdx}`} className={qIdx > 0 ? "mt-1" : undefined}>
              {renderInlineMarkdown(qLine, `q-${start}-${qIdx}`)}
            </p>
          ))}
        </blockquote>
      );
      continue;
    }

    // Unordered list (- or * followed by space)
    if (/^\s*[-*•]\s+/.test(line)) {
      const items: string[] = [];
      const start = i;
      while (i < lines.length && /^\s*[-*•]\s+/.test(lines[i])) {
        items.push(lines[i].replace(/^\s*[-*•]\s+/, ""));
        i += 1;
      }
      blocks.push(
        <ul key={`ul-${start}`} className="list-disc space-y-1 pl-4 text-slate-100">
          {items.map((item, idx) => (
            <li key={`ul-${start}-${idx}`}>
              {renderInlineMarkdown(item, `ul-${start}-${idx}`)}
            </li>
          ))}
        </ul>
      );
      continue;
    }

    // Ordered list (1. ...)
    if (/^\s*\d+\.\s+/.test(line)) {
      const items: string[] = [];
      const start = i;
      while (i < lines.length && /^\s*\d+\.\s+/.test(lines[i])) {
        items.push(lines[i].replace(/^\s*\d+\.\s+/, ""));
        i += 1;
      }
      blocks.push(
        <ol key={`ol-${start}`} className="list-decimal space-y-1 pl-4 text-slate-100">
          {items.map((item, idx) => (
            <li key={`ol-${start}-${idx}`}>
              {renderInlineMarkdown(item, `ol-${start}-${idx}`)}
            </li>
          ))}
        </ol>
      );
      continue;
    }

    // Paragraph (collect consecutive plain text lines until blank line or structural block)
    const paraLines: string[] = [];
    const start = i;
    while (
      i < lines.length &&
      lines[i].trim() !== "" &&
      !/^\s{0,3}#{1,3}\s+/.test(lines[i]) &&
      !/^\s*>\s?/.test(lines[i]) &&
      !/^\s*[-*•]\s+/.test(lines[i]) &&
      !/^\s*\d+\.\s+/.test(lines[i])
    ) {
      paraLines.push(lines[i]);
      i += 1;
    }
    blocks.push(
      <p key={`p-${start}`} className="leading-relaxed">
        {paraLines.map((pLine, pIdx) => (
          <React.Fragment key={`p-${start}-${pIdx}`}>
            {pIdx > 0 && <br />}
            {renderInlineMarkdown(pLine, `p-${start}-${pIdx}`)}
          </React.Fragment>
        ))}
      </p>
    );
  }

  return <div className="space-y-2">{blocks}</div>;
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
                className={`rounded-xl px-3.5 py-2.5 leading-relaxed ${
                  msg.role === "user"
                    ? "ml-6 whitespace-pre-wrap bg-amber-200/15 text-amber-50 ring-1 ring-amber-200/25"
                    : "mr-4 bg-slate-900/80 text-slate-100 ring-1 ring-slate-300/10"
                }`}
              >
                {msg.role === "assistant"
                  ? renderFormattedAssistantMessage(msg.content)
                  : msg.content}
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
