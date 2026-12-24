"use client";

import React, { useState } from "react";
import type { StanzaData } from "@/content/types";

interface SnowyStageProps {
  poemSlug?: string;
  stanzas: StanzaData[];
  activeIndex: number;
  pureView: boolean;
}

interface FlakeSpec {
  left: string;
  size: number;
  duration: string;
  delay: string;
  opacity: number;
}

const SNOWFLAKES: FlakeSpec[] = [
  { left: "4%", size: 3, duration: "13s", delay: "-2s", opacity: 0.45 },
  { left: "9%", size: 2, duration: "16s", delay: "-9s", opacity: 0.35 },
  { left: "15%", size: 4, duration: "11s", delay: "-5s", opacity: 0.55 },
  { left: "21%", size: 2, duration: "18s", delay: "-12s", opacity: 0.3 },
  { left: "27%", size: 3, duration: "14s", delay: "-4s", opacity: 0.5 },
  { left: "34%", size: 2, duration: "17s", delay: "-7s", opacity: 0.4 },
  { left: "41%", size: 4, duration: "12s", delay: "-10s", opacity: 0.55 },
  { left: "48%", size: 2, duration: "19s", delay: "-3s", opacity: 0.32 },
  { left: "54%", size: 3, duration: "15s", delay: "-8s", opacity: 0.48 },
  { left: "61%", size: 2, duration: "16s", delay: "-14s", opacity: 0.38 },
  { left: "68%", size: 4, duration: "13s", delay: "-1s", opacity: 0.5 },
  { left: "74%", size: 2, duration: "17s", delay: "-11s", opacity: 0.35 },
  { left: "80%", size: 3, duration: "14s", delay: "-6s", opacity: 0.45 },
  { left: "86%", size: 4, duration: "12s", delay: "-4s", opacity: 0.55 },
  { left: "92%", size: 2, duration: "18s", delay: "-9s", opacity: 0.36 },
  { left: "97%", size: 3, duration: "15s", delay: "-2s", opacity: 0.42 },
];

const STANZA_PALETTES: Record<number, { sky: string; glow: string }> = {
  1: {
    sky: "radial-gradient(ellipse at 72% 24%, rgba(56, 84, 114, 0.38), rgba(11, 17, 24, 0.96) 72%)",
    glow: "rgba(182, 206, 228, 0.14)",
  },
  2: {
    sky: "radial-gradient(ellipse at 52% 48%, rgba(44, 72, 98, 0.42), rgba(9, 15, 22, 0.97) 75%)",
    glow: "rgba(154, 190, 220, 0.16)",
  },
  3: {
    sky: "radial-gradient(ellipse at 32% 38%, rgba(62, 82, 112, 0.4), rgba(10, 15, 22, 0.97) 74%)",
    glow: "rgba(216, 184, 120, 0.14)",
  },
  4: {
    sky: "radial-gradient(ellipse at 50% 35%, rgba(34, 52, 74, 0.44), rgba(7, 11, 17, 0.98) 72%)",
    glow: "rgba(159, 180, 199, 0.15)",
  },
};

export default function SnowyStage({
  poemSlug = "stopping-by-woods",
  stanzas,
  activeIndex,
  pureView,
}: SnowyStageProps) {
  const isAutumn = poemSlug === "ode-to-autumn";
  const [failedPaths, setFailedPaths] = useState<Record<string, boolean>>({});
  const [loadedPaths, setLoadedPaths] = useState<Record<string, boolean>>({});

  const activeStanza = stanzas[activeIndex] ?? stanzas[0];
  const palette = STANZA_PALETTES[activeStanza.number] ?? STANZA_PALETTES[1];
  const activeHasImage =
    loadedPaths[activeStanza.imagePath] === true && failedPaths[activeStanza.imagePath] !== true;

  return (
    <div className="fixed inset-0 overflow-hidden bg-[#0b1118] select-none" aria-hidden="true">
      {/* Rendered stanza artwork layers with smooth cross-dissolve */}
      {stanzas.map((stanza, index) => {
        const isActive = index === activeIndex;
        const hasFailed = failedPaths[stanza.imagePath] === true;
        const isLoaded = loadedPaths[stanza.imagePath] === true;

        return (
          <div
            key={stanza.id}
            className="absolute inset-0 transition-opacity duration-1000 ease-in-out"
            style={{
              opacity: isActive && isLoaded && !hasFailed ? 1 : 0,
              pointerEvents: "none",
            }}
          >
            {/* eslint-disable-next-line @next/next/no-img-element */}
            <img
              src={stanza.imagePath}
              alt={`Illustrated winter scene for Stanza ${stanza.number}: ${stanza.heading}`}
              className="h-full w-full object-cover scene-drift"
              onLoad={() => {
                setLoadedPaths((prev) =>
                  prev[stanza.imagePath] ? prev : { ...prev, [stanza.imagePath]: true }
                );
                setFailedPaths((prev) =>
                  prev[stanza.imagePath] ? { ...prev, [stanza.imagePath]: false } : prev
                );
              }}
              onError={() => {
                setFailedPaths((prev) =>
                  prev[stanza.imagePath] ? prev : { ...prev, [stanza.imagePath]: true }
                );
              }}
            />
          </div>
        );
      })}

      {/* Atmospheric fallback placeholder when stanza scene.png has not yet been placed */}
      {!activeHasImage && (
        <div
          className="absolute inset-0 transition-all duration-1000 ease-in-out"
          style={{ background: palette.sky }}
        >
          <svg
            viewBox="0 0 1440 900"
            preserveAspectRatio="xMidYMid slice"
            className="h-full w-full opacity-55 scene-drift"
          >
            <defs>
              <linearGradient id="mistGrad" x1="0" y1="0" x2="0" y2="1">
                <stop offset="0%" stopColor="#1b2b3b" stopOpacity="0.1" />
                <stop offset="55%" stopColor="#1e3145" stopOpacity="0.45" />
                <stop offset="100%" stopColor="#0a1017" stopOpacity="0.95" />
              </linearGradient>
            </defs>

            {/* Distant ridge & frozen lake reflection (emphasized from stanza 2 onward) */}
            <ellipse
              cx="480"
              cy="640"
              rx={activeStanza.number >= 2 ? 420 : 280}
              ry="48"
              fill={palette.glow}
            />

            {/* Stylized twilight pine silhouettes */}
            {[
              80, 145, 210, 290, 360, 880, 960, 1035, 1110, 1190, 1265, 1340,
            ].map((x, idx) => {
              const height = 220 + ((idx * 53 + activeStanza.number * 29) % 180);
              const baseY = 670;
              return (
                <g key={x} opacity={0.42 + (idx % 3) * 0.14}>
                  <polygon
                    points={`${x},${baseY - height} ${x - 42},${baseY} ${x + 42},${baseY}`}
                    fill="#0d1722"
                  />
                  <polygon
                    points={`${x},${baseY - height + 40} ${x - 54},${baseY + 20} ${x + 54},${baseY + 20}`}
                    fill="#09111a"
                  />
                </g>
              );
            })}

            {/* Snow-covered road curving onward */}
            <path
              d="M 590 900 Q 670 720 790 615 Q 845 570 915 545 L 950 550 Q 875 590 835 640 Q 765 735 745 900 Z"
              fill="rgba(218, 229, 240, 0.08)"
            />

            {/* Subtle lamp / harness bell warm highlight on Stanza 3 */}
            {activeStanza.number === 3 && (
              <circle cx="715" cy="610" r="95" fill="rgba(216, 184, 120, 0.1)" />
            )}

            <rect x="0" y="0" width="1440" height="900" fill="url(#mistGrad)" />
          </svg>

          {/* Subtle bottom-left notice so user knows where scene.png will appear automatically */}
          {!pureView && (
            <div className="pointer-events-none fixed bottom-20 left-5 z-10 hidden max-w-sm rounded-xl border border-slate-400/20 bg-slate-950/55 px-3.5 py-2.5 text-xs text-slate-300/85 backdrop-blur-md md:block">
              <p className="font-medium text-slate-200">{activeStanza.placeholderCaption}</p>
              <p className="mt-1 text-[11px] leading-relaxed text-slate-400">
                {activeStanza.visualBriefSummary}
              </p>
              <p className="mt-1.5 font-mono text-[10px] text-amber-200/75">
                Awaiting artwork: public{activeStanza.imagePath}
              </p>
            </div>
          )}
        </div>
      )}

      {/* Subtle falling snow / autumn dust layer */}
      <div className="pointer-events-none absolute inset-0 overflow-hidden">
        {SNOWFLAKES.map((flake, idx) => (
          <span
            key={idx}
            className={`snowflake absolute -top-4 rounded-full ${
              isAutumn ? "bg-amber-200/70" : "bg-slate-100/80"
            }`}
            style={{
              left: flake.left,
              width: `${flake.size}px`,
              height: `${flake.size}px`,
              opacity: flake.opacity,
              animationDuration: flake.duration,
              animationDelay: flake.delay,
              filter: "blur(0.4px)",
            }}
          />
        ))}
      </div>

      {/* Balanced edge vignette preserving central visual focus while keeping verse legible */}
      <div
        className="pointer-events-none absolute inset-0 transition-opacity duration-700"
        style={{
          opacity: pureView ? 0.3 : 1,
          background:
            "linear-gradient(180deg, rgba(8,13,20,0.62) 0%, rgba(8,13,20,0.18) 28%, rgba(8,13,20,0.22) 64%, rgba(8,13,20,0.82) 100%)",
        }}
      />
    </div>
  );
}
