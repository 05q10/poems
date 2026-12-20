"use client";

import React, { useState } from "react";
import { X } from "lucide-react";
import type { PoemMetadata, StanzaData } from "@/content/types";

interface StudyDrawerProps {
  metadata: PoemMetadata;
  stanza: StanzaData;
  isOpen: boolean;
  onClose: () => void;
}

type TabKey = "notes" | "devices" | "meaning" | "takeaways";

const TABS: { key: TabKey; label: string }[] = [
  { key: "notes", label: "Lines & Words" },
  { key: "devices", label: "Devices & Senses" },
  { key: "meaning", label: "Literal vs. Symbolic" },
  { key: "takeaways", label: "Key Points" },
];

export default function StudyDrawer({ metadata, stanza, isOpen, onClose }: StudyDrawerProps) {
  const [activeTab, setActiveTab] = useState<TabKey>("notes");

  if (!isOpen) {
    return null;
  }

  return (
    <aside
      aria-label={`Study notes for Stanza ${stanza.number}`}
      className="fixed inset-y-0 right-0 z-40 flex w-full max-w-lg flex-col border-l border-slate-300/15 bg-[#0b121b]/95 text-slate-100 shadow-2xl backdrop-blur-xl"
    >
      <div className="flex items-start justify-between gap-3 border-b border-slate-300/15 px-5 py-4">
        <div>
          <p className="text-xs font-medium tracking-[0.16em] text-amber-200/85 uppercase">
            Study Guide · Stanza {stanza.number} ({stanza.lineRange})
          </p>
          <h2 className="font-poetry mt-1 text-2xl text-slate-50">{stanza.heading}</h2>
        </div>
        <button
          type="button"
          onClick={onClose}
          aria-label="Close study drawer"
          className="rounded-full p-1.5 text-slate-300 transition hover:bg-white/10 hover:text-white"
        >
          <X className="h-5 w-5" />
        </button>
      </div>

      {/* Tab strip */}
      <div
        role="tablist"
        aria-label="Study note sections"
        className="flex gap-1.5 overflow-x-auto border-b border-slate-300/10 px-4 py-2.5"
      >
        {TABS.map((tab) => {
          const active = activeTab === tab.key;
          return (
            <button
              key={tab.key}
              type="button"
              role="tab"
              aria-selected={active}
              onClick={() => setActiveTab(tab.key)}
              className={`shrink-0 rounded-full px-3.5 py-1.5 text-xs font-medium transition sm:text-sm ${
                active
                  ? "bg-amber-200/15 text-amber-100 ring-1 ring-amber-200/40"
                  : "text-slate-300/85 hover:bg-white/5 hover:text-white"
              }`}
            >
              {tab.label}
            </button>
          );
        })}
      </div>

      {/* Scrollable panel body */}
      <div className="flex-1 space-y-5 overflow-y-auto px-5 py-5 text-base leading-relaxed">
        {activeTab === "notes" && (
          <>
            <div className="rounded-2xl border border-slate-300/10 bg-slate-900/60 p-4">
              <p className="text-xs font-semibold tracking-wider text-slate-400 uppercase">
                Setting the Moment
              </p>
              <p className="mt-1.5 text-slate-200">{stanza.introduction}</p>
            </div>

            <div>
              <h3 className="mb-2.5 text-xs font-semibold tracking-wider text-slate-400 uppercase">
                Line-by-Line Explanation
              </h3>
              <div className="space-y-3">
                {stanza.lines.map((line) => (
                  <div
                    key={line.lineNumber}
                    className="rounded-xl border border-slate-300/10 bg-slate-900/45 p-3.5"
                  >
                    <p className="font-poetry text-lg text-amber-100">
                      <span className="mr-2 font-mono text-xs text-slate-400">
                        L{line.lineNumber}
                      </span>
                      {line.text}
                    </p>
                    <p className="mt-1.5 text-sm leading-relaxed text-slate-200/95 sm:text-base">
                      {line.explanation}
                    </p>
                  </div>
                ))}
              </div>
            </div>

            <div>
              <h3 className="mb-2.5 text-xs font-semibold tracking-wider text-slate-400 uppercase">
                Vocabulary &amp; Phrases
              </h3>
              <dl className="space-y-2.5">
                {stanza.vocabulary.map((item) => (
                  <div
                    key={item.term}
                    className="rounded-xl border border-slate-300/10 bg-slate-900/40 p-3"
                  >
                    <dt className="text-base font-medium text-amber-100">{item.term}</dt>
                    <dd className="mt-1 text-sm text-slate-200/95 sm:text-base">{item.definition}</dd>
                  </div>
                ))}
              </dl>
            </div>
          </>
        )}

        {activeTab === "devices" && (
          <>
            <div className="rounded-xl border border-slate-300/10 bg-slate-900/50 p-3.5 text-sm text-slate-300">
              <strong className="text-slate-100">Form &amp; Meter:</strong> {metadata.form} ·{" "}
              {metadata.meter} · Stanza scheme{" "}
              <span className="font-mono text-amber-200">{stanza.rhymeScheme}</span>
            </div>

            <div>
              <h3 className="mb-2.5 text-xs font-semibold tracking-wider text-slate-400 uppercase">
                Literary Devices
              </h3>
              <div className="space-y-3">
                {stanza.literaryDevices.map((device) => (
                  <div
                    key={`${device.name}-${device.evidence}`}
                    className="rounded-xl border border-slate-300/10 bg-slate-900/45 p-3.5"
                  >
                    <p className="text-base font-medium text-amber-100">{device.name}</p>
                    <p className="font-poetry mt-1 text-base text-slate-100 italic">
                      &ldquo;{device.evidence}&rdquo;
                    </p>
                    <p className="mt-1.5 text-sm text-slate-200/95 sm:text-base">{device.effect}</p>
                  </div>
                ))}
              </div>
            </div>

            <div>
              <h3 className="mb-2.5 text-xs font-semibold tracking-wider text-slate-400 uppercase">
                Imagery &amp; Sensory Details
              </h3>
              <div className="space-y-2.5">
                {stanza.imagery.map((detail, idx) => (
                  <div
                    key={idx}
                    className="rounded-xl border border-slate-300/10 bg-slate-900/40 p-3"
                  >
                    <span className="inline-block rounded-full bg-slate-800 px-2.5 py-0.5 text-xs font-medium tracking-wider text-amber-200 uppercase">
                      {detail.sense}
                    </span>
                    <p className="font-poetry mt-1.5 text-base text-slate-100 italic">
                      &ldquo;{detail.quote}&rdquo;
                    </p>
                    <p className="mt-1 text-sm text-slate-200">{detail.note}</p>
                  </div>
                ))}
              </div>
            </div>
          </>
        )}

        {activeTab === "meaning" && (
          <>
            <div>
              <h3 className="mb-2 text-xs font-semibold tracking-wider text-slate-400 uppercase">
                Themes Developed Here
              </h3>
              <ul className="space-y-2 text-sm text-slate-200 sm:text-base">
                {stanza.themes.map((theme) => (
                  <li
                    key={theme}
                    className="rounded-lg border border-slate-300/10 bg-slate-900/45 px-3 py-2"
                  >
                    {theme}
                  </li>
                ))}
              </ul>
            </div>

            <div>
              <h3 className="mb-2 text-xs font-semibold tracking-wider text-emerald-300/85 uppercase">
                What the Poem Explicitly States (Literal)
              </h3>
              <ul className="list-disc space-y-2 pl-5 text-sm text-slate-200 sm:text-base">
                {stanza.literalVsInterpretation.literalFacts.map((fact) => (
                  <li key={fact}>{fact}</li>
                ))}
              </ul>
            </div>

            <div>
              <h3 className="mb-2 text-xs font-semibold tracking-wider text-amber-200/85 uppercase">
                Symbolic Interpretations (Not Explicitly Named)
              </h3>
              <div className="space-y-2.5">
                {stanza.literalVsInterpretation.interpretations.map((interp) => (
                  <div
                    key={interp.claim}
                    className="rounded-xl border border-amber-200/15 bg-amber-950/15 p-3"
                  >
                    <p className="text-base font-medium text-amber-100">{interp.claim}</p>
                    <p className="mt-1 text-sm text-slate-200/95 sm:text-base">{interp.note}</p>
                  </div>
                ))}
              </div>
            </div>

            <div className="rounded-xl border border-slate-300/10 bg-slate-900/45 p-3.5 text-sm text-slate-300">
              <p className="font-semibold text-slate-100">Textual &amp; Artistic Source Notes</p>
              <p className="mt-1.5">{metadata.artisticContinuityNote}</p>
              <ul className="mt-2 list-disc space-y-1.5 pl-4 text-xs text-slate-300/90 sm:text-sm">
                {metadata.textualVariants.map((variant) => (
                  <li key={variant.line}>
                    <span className="font-medium text-slate-300">Line {variant.line}:</span>{" "}
                    &ldquo;{variant.canonical}&rdquo; ({variant.variants})
                  </li>
                ))}
              </ul>
            </div>
          </>
        )}

        {activeTab === "takeaways" && (
          <>
            <div>
              <h3 className="mb-2 text-xs font-semibold tracking-wider text-slate-400 uppercase">
                Connections Across the Poem
              </h3>
              <p className="rounded-xl border border-slate-300/10 bg-slate-900/50 p-3.5 text-sm leading-relaxed text-slate-200 sm:text-base">
                {stanza.connections}
              </p>
            </div>

            <div>
              <h3 className="mb-2 text-xs font-semibold tracking-wider text-slate-400 uppercase">
                Key Takeaways to Remember
              </h3>
              <ul className="space-y-2">
                {stanza.takeaways.map((point) => (
                  <li
                    key={point}
                    className="rounded-xl border border-slate-300/10 bg-slate-900/45 p-3.5 text-sm text-slate-200 sm:text-base"
                  >
                    {point}
                  </li>
                ))}
              </ul>
            </div>
          </>
        )}
      </div>
    </aside>
  );
}
