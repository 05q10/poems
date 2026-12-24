"use client";

import React, { useCallback, useEffect, useState } from "react";
import { X } from "lucide-react";
import type { PoemMetadata, StanzaData } from "@/content/types";
import { loadAtlasManifest } from "@/lib/atlas/loader";
import type { AtlasManifest } from "@/lib/atlas/types";
import SnowyStage from "@/components/SnowyStage";
import SparkPoemStage from "@/components/SparkPoemStage";
import StanzaNavigation from "@/components/StanzaNavigation";
import StanzaReader from "@/components/StanzaReader";
import StudyDrawer from "@/components/StudyDrawer";
import PoetryTutorChat from "@/components/PoetryTutorChat";

interface PoemExperienceProps {
  poemSlug: string;
  metadata: PoemMetadata;
  stanzas: StanzaData[];
  manifestUrl?: string;
}

export default function PoemExperience({
  poemSlug,
  metadata,
  stanzas,
  manifestUrl,
}: PoemExperienceProps) {
  const [activeIndex, setActiveIndex] = useState(0);
  const [selectedLineNumber, setSelectedLineNumber] = useState<number | null>(null);
  const [studyOpen, setStudyOpen] = useState(false);
  const [pureView, setPureView] = useState(false);

  const [manifest, setManifest] = useState<AtlasManifest | null>(null);
  const [loadProgress, setLoadProgress] = useState(0);
  const [sparkReady, setSparkReady] = useState(false);
  const [sparkError, setSparkError] = useState<string | null>(null);
  const [zoomApproachProgress, setZoomApproachProgress] = useState(0);
  const [resetSignal, setResetSignal] = useState(0);

  const activeStanza = stanzas[activeIndex] ?? stanzas[0];
  const has3D = Boolean(manifestUrl && !sparkError);
  const selectedLine =
    selectedLineNumber !== null
      ? activeStanza.lines.find((line) => line.lineNumber === selectedLineNumber) ??
        null
      : null;

  useEffect(() => {
    if (!manifestUrl) return;
    let active = true;
    loadAtlasManifest(manifestUrl, false)
      .then((data) => {
        if (active) setManifest(data);
      })
      .catch((err) => {
        if (active) {
          setSparkError(
            err instanceof Error ? err.message : "Could not load 3D Atlas scene"
          );
        }
      });

    return () => {
      active = false;
    };
  }, [manifestUrl]);

  useEffect(() => {
    function handleKeyDown(event: KeyboardEvent) {
      const target = event.target as HTMLElement | null;
      if (
        target &&
        (target.tagName === "INPUT" ||
          target.tagName === "TEXTAREA" ||
          target.isContentEditable)
      ) {
        return;
      }

      if (event.key === "ArrowRight") {
        setActiveIndex((prev) => Math.min(stanzas.length - 1, prev + 1));
        setSelectedLineNumber(null);
        setZoomApproachProgress(0);
      } else if (event.key === "ArrowLeft") {
        setActiveIndex((prev) => Math.max(0, prev - 1));
        setSelectedLineNumber(null);
        setZoomApproachProgress(0);
      }
    }

    window.addEventListener("keydown", handleKeyDown);
    return () => window.removeEventListener("keydown", handleKeyDown);
  }, [stanzas.length]);

  const handleZoomTransition = useCallback(
    (direction: "next" | "prev") => {
      setActiveIndex((prev) => {
        const next = direction === "next" ? prev + 1 : prev - 1;
        return Math.max(0, Math.min(stanzas.length - 1, next));
      });
      setSelectedLineNumber(null);
      setZoomApproachProgress(0);
    },
    [stanzas.length]
  );

  const handleOpenStudyFromReader = useCallback(() => {
    setSelectedLineNumber(null);
    setStudyOpen(true);
  }, []);

  const handleToggleStudy = useCallback(() => {
    setStudyOpen((prev) => {
      const next = !prev;
      if (next) {
        setSelectedLineNumber(null);
      }
      return next;
    });
  }, []);

  const matchedFrameIndex = manifest
    ? manifest.frames.findIndex(
        (frame) =>
          frame.stanzaNumber === activeStanza.number ||
          frame.id === activeStanza.id
      )
    : -1;
  const activeFrameIndex = Math.max(0, matchedFrameIndex);

  return (
    <main className="relative min-h-screen w-full overflow-hidden bg-[#0b1118]">
      {/* 2D fallback / instant painted stage visible underneath until Spark 3D completes streaming */}
      {(!sparkReady || sparkError || !manifestUrl) && (
        <SnowyStage
          poemSlug={poemSlug}
          stanzas={stanzas}
          activeIndex={activeIndex}
          pureView={pureView}
        />
      )}

      {/* Full-viewport Spark 3D Atlas Viewfinder scene when manifest is configured */}
      {manifest && !sparkError && (
        <div className="fixed inset-0 z-0">
          <SparkPoemStage
            poemSlug={poemSlug}
            manifest={manifest}
            activeFrameIndex={activeFrameIndex}
            totalStanzas={stanzas.length}
            resetSignal={resetSignal}
            onZoomTransition={handleZoomTransition}
            onZoomApproachProgress={setZoomApproachProgress}
            onLoadProgress={setLoadProgress}
            onReady={() => setSparkReady(true)}
            onError={setSparkError}
          />
        </div>
      )}

      {/* Subtle corner loading pill while Spark streams the Viewfinder splat frames */}
      {manifestUrl && !sparkReady && !sparkError && (
        <div className="pointer-events-none fixed top-24 right-4 z-20 rounded-xl border border-slate-300/20 bg-slate-950/75 px-4 py-2.5 text-sm text-slate-200 shadow-lg backdrop-blur-md sm:top-auto sm:right-auto sm:bottom-6 sm:left-6">
          <div className="flex items-center gap-2">
            <span className="h-2 w-2 animate-pulse rounded-full bg-amber-300" />
            <span>
              {poemSlug === "ode-to-autumn"
                ? "Loading 3D autumn scene…"
                : "Loading 3D winter scene…"}{" "}
              {Math.round(loadProgress * 100)}%
            </span>
          </div>
          <div className="mt-1.5 h-1 w-48 overflow-hidden rounded-full bg-slate-700/70">
            <div
              className="h-full bg-amber-200/85 transition-all duration-200"
              style={{ width: `${Math.round(loadProgress * 100)}%` }}
            />
          </div>
        </div>
      )}

      <StanzaNavigation
        metadata={metadata}
        stanzas={stanzas}
        activeIndex={activeIndex}
        onSelectStanza={(idx) => {
          setActiveIndex(idx);
          setSelectedLineNumber(null);
          setZoomApproachProgress(0);
        }}
        studyOpen={studyOpen}
        onToggleStudy={handleToggleStudy}
        pureView={pureView}
        onTogglePureView={() => setPureView((prev) => !prev)}
        has3DScene={Boolean(manifest && sparkReady && !sparkError)}
        zoomApproachProgress={zoomApproachProgress}
        onResetCamera={() => {
          setZoomApproachProgress(0);
          setResetSignal((n) => n + 1);
        }}
      />

      {/* Soft edge-only perimeter feathering so central scenery stays vibrant and clear */}
      {!pureView && (
        <div
          aria-hidden="true"
          className="pointer-events-none fixed inset-0 z-[1]"
          style={{
            background:
              "linear-gradient(to top, rgba(6,10,16,0.58) 0%, rgba(6,10,16,0.16) 18%, rgba(6,10,16,0) 36%), linear-gradient(to bottom, rgba(6,10,16,0.48) 0%, rgba(6,10,16,0) 16%)",
          }}
        />
      )}

      {/* Chic lower-left floating stanza card leaving center & right scenery unobstructed */}
      <div className="pointer-events-none fixed right-3 bottom-24 left-3 z-20 flex justify-center sm:right-auto sm:bottom-20 sm:left-7 sm:justify-start">
        <StanzaReader
          stanza={activeStanza}
          pureView={pureView}
          selectedLineNumber={selectedLineNumber}
          onSelectLine={setSelectedLineNumber}
          onOpenStudy={handleOpenStudyFromReader}
          compactDock={has3D && sparkReady}
        />
      </div>

      {/* Line-by-line explanation docked higher on the right; automatically disappears when Study Notes opens */}
      {selectedLine && !studyOpen && !pureView && (
        <aside
          aria-label={`Explanation for Line ${selectedLine.lineNumber}`}
          className="pointer-events-auto fixed top-28 right-4 z-20 w-[calc(100vw-2rem)] sm:top-24 sm:right-7 sm:bottom-auto sm:w-[430px]"
          style={{ maxWidth: "440px" }}
        >
          <div className="rounded-2xl border border-slate-200/15 border-r-2 border-r-amber-200/55 bg-gradient-to-bl from-[#080e16]/82 via-[#09101a]/72 to-[#0b131e]/62 p-5 shadow-[0_18px_50px_rgba(4,8,14,0.68)] backdrop-blur-sm sm:p-6">
            <div className="flex items-start justify-between gap-2">
              <span className="text-xs font-semibold tracking-[0.16em] text-amber-200/90 uppercase sm:text-sm">
                Line {selectedLine.lineNumber} Explained
              </span>
              <button
                type="button"
                onClick={() => setSelectedLineNumber(null)}
                aria-label="Close line explanation"
                className="rounded-full p-1 text-slate-300 transition hover:bg-white/10 hover:text-white"
              >
                <X className="h-4 w-4" />
              </button>
            </div>
            <p className="font-poetry mt-2.5 text-lg leading-snug text-amber-100 sm:text-xl">
              &ldquo;{selectedLine.text}&rdquo;
            </p>
            <p className="mt-3 text-base leading-relaxed text-slate-100 sm:text-[17px] sm:leading-relaxed">
              {selectedLine.explanation}
            </p>
          </div>
        </aside>
      )}

      <StudyDrawer
        metadata={metadata}
        stanza={activeStanza}
        isOpen={studyOpen}
        onClose={() => setStudyOpen(false)}
      />

      <PoetryTutorChat
        poemSlug={poemSlug}
        poemAuthor={metadata.author}
        stanza={activeStanza}
      />
    </main>
  );
}
