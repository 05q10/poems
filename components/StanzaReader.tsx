"use client";

import React, { useState } from "react";
import { ChevronDown, ChevronUp, Sparkles } from "lucide-react";
import type { StanzaData } from "@/content/types";

interface StanzaReaderProps {
  stanza: StanzaData;
  pureView: boolean;
  selectedLineNumber: number | null;
  onSelectLine: (lineNumber: number | null) => void;
  onOpenStudy: () => void;
  compactDock?: boolean;
}

export default function StanzaReader({
  stanza,
  pureView,
  selectedLineNumber,
  onSelectLine,
  onOpenStudy,
  compactDock = false,
}: StanzaReaderProps) {
  const [showParaphrase, setShowParaphrase] = useState(false);
  const [collapsed, setCollapsed] = useState(false);

  if (pureView) {
    return null;
  }

  if (collapsed) {
    return (
      <div className="pointer-events-auto">
        <button
          type="button"
          onClick={() => setCollapsed(false)}
          className="inline-flex items-center gap-2 rounded-full border border-amber-200/35 bg-[#080e16]/80 px-4 py-2 text-sm font-medium text-amber-100 shadow-lg backdrop-blur-sm transition hover:border-amber-200/60 hover:bg-[#0b131e]/95"
        >
          <ChevronUp className="h-4 w-4 text-amber-200/85" />
          <span>Show Stanza {stanza.number}</span>
        </button>
      </div>
    );
  }

  return (
    <section
      key={stanza.id}
      aria-label={`Stanza ${stanza.number}: ${stanza.heading}`}
      className="pointer-events-auto w-full sm:w-[440px]"
      style={{ maxWidth: "450px" }}
    >
      <div
        className={`rounded-2xl border border-slate-200/15 border-l-2 border-l-amber-200/55 shadow-[0_18px_50px_rgba(4,8,14,0.65)] backdrop-blur-sm transition-all duration-500 ${
          compactDock
            ? "bg-gradient-to-br from-[#080e16]/76 via-[#09101a]/64 to-[#0b131e]/52 p-4 sm:p-5"
            : "bg-gradient-to-br from-[#080e16]/82 via-[#09101a]/70 to-[#0b131e]/58 p-4 sm:p-5"
        }`}
      >
        {/* Minimal editorial header */}
        <div className="mb-3 flex items-center justify-between gap-2 text-xs tracking-[0.16em] text-slate-300/80 uppercase">
          <span className="font-medium text-amber-200/90">
            Stanza {stanza.number} · {stanza.rhymeScheme}
          </span>
          <div className="flex items-center gap-2">
            <span className="hidden text-xs tracking-normal text-slate-300/80 normal-case sm:inline">
              Tap a line
            </span>
            <button
              type="button"
              onClick={() => setCollapsed(true)}
              title="Minimize verse card"
              aria-label="Minimize verse card"
              className="rounded-full p-1 text-slate-400 transition hover:bg-white/10 hover:text-slate-100"
            >
              <ChevronDown className="h-4 w-4" />
            </button>
          </div>
        </div>

        {/* Clean editorial verse lines sized comfortably for young readers */}
        <div className="max-h-[48vh] space-y-1.5 overflow-y-auto pr-1">
          {stanza.lines.map((line, index) => {
            const isSelected = selectedLineNumber === line.lineNumber;
            const firstChar = index === 0 ? line.text.slice(0, 1) : "";
            const restText = index === 0 ? line.text.slice(1) : line.text;

            return (
              <button
                key={line.lineNumber}
                type="button"
                onClick={() =>
                  onSelectLine(isSelected ? null : line.lineNumber)
                }
                aria-expanded={isSelected}
                className={`group flex w-full items-baseline gap-3 rounded-xl px-2.5 py-1.5 text-left transition ${
                  isSelected
                    ? "bg-amber-200/14 ring-1 ring-amber-200/40"
                    : "hover:bg-white/[0.06]"
                }`}
              >
                <span className="w-4 shrink-0 font-mono text-xs text-slate-400/80">
                  {line.lineNumber}
                </span>
                <span
                  className="font-poetry text-lg leading-[1.6] text-slate-50 sm:text-[21px]"
                  style={{ textShadow: "0 1px 10px rgba(0,0,0,0.85)" }}
                >
                  {index === 0 ? (
                    <>
                      <span className="text-[22px] font-medium text-amber-200/95 sm:text-[24px]">
                        {firstChar}
                      </span>
                      {restText}
                    </>
                  ) : (
                    line.text
                  )}
                </span>
              </button>
            );
          })}
        </div>

        {/* Optional full-stanza kid-friendly summary */}
        {showParaphrase && (
          <div className="mt-3 max-h-32 overflow-y-auto pr-1">
            <p className="rounded-xl border border-slate-300/15 bg-slate-950/70 px-3.5 py-2.5 text-sm leading-relaxed text-slate-100/95">
              {stanza.paraphrase}
            </p>
          </div>
        )}

        {/* Clear bottom controls */}
        <div className="mt-3.5 flex items-center justify-between gap-3 border-t border-slate-200/12 pt-3 text-xs sm:text-sm">
          <div className="flex items-center gap-4">
            <button
              type="button"
              onClick={() => setShowParaphrase((prev) => !prev)}
              className="font-medium text-slate-200 underline decoration-slate-400/60 underline-offset-4 transition hover:text-amber-100"
            >
              {showParaphrase ? "Hide summary" : "Summary"}
            </button>
            <button
              type="button"
              onClick={onOpenStudy}
              className="inline-flex items-center gap-1.5 font-medium text-amber-200 transition hover:text-amber-100"
            >
              <Sparkles className="h-3.5 w-3.5" />
              <span>Study Notes</span>
            </button>
          </div>
          <span className="hidden truncate text-xs italic text-slate-300/80 sm:inline">
            {stanza.atmosphere}
          </span>
        </div>
      </div>
    </section>
  );
}
