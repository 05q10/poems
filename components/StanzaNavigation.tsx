"use client";

import React from "react";
import Link from "next/link";
import {
  ArrowLeft,
  BookOpen,
  ChevronLeft,
  ChevronRight,
  Eye,
  EyeOff,
  RotateCcw,
} from "lucide-react";
import type { PoemMetadata, StanzaData } from "@/content/types";

interface StanzaNavigationProps {
  metadata: PoemMetadata;
  stanzas: StanzaData[];
  activeIndex: number;
  onSelectStanza: (index: number) => void;
  studyOpen: boolean;
  onToggleStudy: () => void;
  pureView: boolean;
  onTogglePureView: () => void;
  has3DScene?: boolean;
  zoomApproachProgress?: number;
  onResetCamera?: () => void;
}

export default function StanzaNavigation({
  metadata,
  stanzas,
  activeIndex,
  onSelectStanza,
  studyOpen,
  onToggleStudy,
  pureView,
  onTogglePureView,
  has3DScene = false,
  zoomApproachProgress = 0,
  onResetCamera,
}: StanzaNavigationProps) {
  const activeStanza = stanzas[activeIndex] ?? stanzas[0];
  const progressPercent = Math.round(((activeIndex + 1) / stanzas.length) * 100);

  return (
    <>
      {/* Top quiet header */}
      <header className="pointer-events-none fixed inset-x-0 top-0 z-30 flex items-start justify-between gap-4 px-4 py-4 sm:px-7 sm:py-5">
        <div
          className={`pointer-events-auto transition-opacity duration-500 ${
            pureView ? "opacity-35 hover:opacity-100" : "opacity-100"
          }`}
        >
          <div className="flex items-center gap-2.5">
            <Link
              href="/"
              className="inline-flex items-center gap-1.5 rounded-full border border-slate-300/20 bg-slate-950/55 px-3 py-1 text-xs font-medium tracking-[0.14em] text-slate-200 uppercase backdrop-blur-md transition hover:border-amber-200/40 hover:text-amber-100"
            >
              <ArrowLeft className="h-3.5 w-3.5" />
              <span>Poems</span>
            </Link>
            <p className="text-xs font-medium tracking-[0.18em] text-slate-300/80 uppercase sm:text-sm">
              {metadata.author} · {metadata.writtenYear}
            </p>
          </div>
          <h1 className="font-poetry mt-1.5 text-xl font-normal tracking-wide text-slate-100 sm:text-3xl">
            {metadata.title}
          </h1>
          <div className="mt-2 flex items-center gap-2.5 text-xs text-slate-200/90 sm:text-sm">
            <span className="rounded-full border border-slate-300/20 bg-slate-900/60 px-3 py-0.5 backdrop-blur-md">
              Stanza {activeStanza.number} of {stanzas.length} · {activeStanza.lineRange}
            </span>
            <span className="hidden text-slate-200/75 sm:inline">{activeStanza.heading}</span>
          </div>
        </div>

        <div className="pointer-events-auto flex items-center gap-2">
          {has3DScene && onResetCamera && (
            <button
              type="button"
              onClick={onResetCamera}
              title="Re-center 3D view on this stanza"
              className="inline-flex items-center gap-1.5 rounded-full border border-slate-300/20 bg-slate-950/60 px-3.5 py-2 text-xs font-medium text-slate-100 backdrop-blur-md transition hover:border-slate-200/40 hover:bg-slate-900/80 sm:text-sm"
            >
              <RotateCcw className="h-4 w-4" />
              <span className="hidden sm:inline">Center</span>
            </button>
          )}

          <button
            type="button"
            onClick={onTogglePureView}
            aria-pressed={pureView}
            title={pureView ? "Show reading overlay" : "Dim text for pure scene view"}
            className="inline-flex items-center gap-1.5 rounded-full border border-slate-300/20 bg-slate-950/60 px-3.5 py-2 text-xs font-medium text-slate-100 backdrop-blur-md transition hover:border-slate-200/40 hover:bg-slate-900/80 sm:text-sm"
          >
            {pureView ? <Eye className="h-4 w-4" /> : <EyeOff className="h-4 w-4" />}
            <span className="hidden sm:inline">{pureView ? "Show Verse" : "Scene View"}</span>
          </button>

          <button
            type="button"
            onClick={onToggleStudy}
            aria-expanded={studyOpen}
            className={`inline-flex items-center gap-1.5 rounded-full border px-4 py-2 text-xs font-medium backdrop-blur-md transition sm:text-sm ${
              studyOpen
                ? "border-amber-200/50 bg-amber-200/15 text-amber-100"
                : "border-slate-300/20 bg-slate-950/60 text-slate-100 hover:border-slate-200/40 hover:bg-slate-900/80"
            }`}
          >
            <BookOpen className="h-4 w-4" />
            <span>Study Notes</span>
          </button>
        </div>
      </header>

      {/* Bottom centered stanza progress pill */}
      <nav
        aria-label="Stanza progression"
        className={`fixed bottom-4 left-1/2 z-30 -translate-x-1/2 transition-opacity duration-500 sm:bottom-6 ${
          pureView ? "opacity-45 hover:opacity-100" : "opacity-100"
        }`}
      >
        <div className="flex flex-col items-center gap-1.5 rounded-2xl border border-slate-300/15 bg-slate-950/70 px-3 py-2 shadow-2xl backdrop-blur-md sm:px-4">
          <div className="flex items-center gap-1.5 sm:gap-2">
            <button
              type="button"
              onClick={() => onSelectStanza(Math.max(0, activeIndex - 1))}
              disabled={activeIndex === 0}
              aria-label="Previous stanza"
              className="inline-flex items-center gap-1 rounded-full px-3 py-1.5 text-xs font-medium text-slate-100 transition hover:bg-white/10 disabled:cursor-not-allowed disabled:opacity-35 sm:text-sm"
            >
              <ChevronLeft className="h-4 w-4" />
              <span className="hidden sm:inline">Prev</span>
            </button>

            <div className="flex items-center gap-1" role="tablist" aria-label="Select stanza">
              {stanzas.map((stanza, index) => {
                const isCurrent = index === activeIndex;
                return (
                  <button
                    key={stanza.id}
                    type="button"
                    role="tab"
                    aria-selected={isCurrent}
                    aria-label={`Jump to Stanza ${stanza.number}: ${stanza.heading}`}
                    onClick={() => onSelectStanza(index)}
                    className={`rounded-full px-3.5 py-1.5 text-xs transition sm:text-sm ${
                      isCurrent
                        ? "border border-amber-200/45 bg-amber-200/15 font-semibold text-amber-100"
                        : "text-slate-300/85 hover:bg-white/10 hover:text-slate-100"
                    }`}
                  >
                    Stanza {stanza.number}
                  </button>
                );
              })}
            </div>

            <button
              type="button"
              onClick={() => onSelectStanza(Math.min(stanzas.length - 1, activeIndex + 1))}
              disabled={activeIndex === stanzas.length - 1}
              aria-label="Next stanza"
              className="inline-flex items-center gap-1 rounded-full px-3 py-1.5 text-xs font-medium text-slate-100 transition hover:bg-white/10 disabled:cursor-not-allowed disabled:opacity-35 sm:text-sm"
            >
              <span className="hidden sm:inline">Next</span>
              <ChevronRight className="h-4 w-4" />
            </button>
          </div>

          {/* Scroll-zoom progress prompt when approaching next stanza in 3D */}
          {zoomApproachProgress > 0.05 && activeIndex < stanzas.length - 1 && (
            <div className="flex w-full items-center justify-between gap-3 px-1 text-xs tracking-wider text-amber-200/90 uppercase">
              <span>Zooming toward Stanza {activeIndex + 2}</span>
              <span>{Math.round(zoomApproachProgress * 100)}%</span>
            </div>
          )}

          {/* Slim progress bar */}
          <div className="h-0.5 w-full overflow-hidden rounded-full bg-slate-700/60">
            <div
              className="h-full rounded-full bg-amber-200/70 transition-all duration-500 ease-out"
              style={{ width: `${progressPercent}%` }}
            />
          </div>
        </div>
      </nav>
    </>
  );
}
