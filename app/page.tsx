import Link from "next/link";
import { ArrowRight, BookOpen, Sparkles } from "lucide-react";
import { POEMS } from "@/content/registry";

export default function PoemsCollectionPage() {
  return (
    <main className="relative min-h-screen overflow-hidden bg-[#0b1118] px-5 py-12 text-[#eef2f6] sm:px-8 sm:py-16">
      {/* Subtle twilight ambiance */}
      <div
        aria-hidden="true"
        className="pointer-events-none fixed inset-0"
        style={{
          background:
            "radial-gradient(ellipse at 70% 18%, rgba(56, 84, 114, 0.34), rgba(11, 17, 24, 0.98) 70%)",
        }}
      />

      <div className="relative z-10 mx-auto max-w-4xl">
        <header className="border-b border-slate-300/15 pb-8">
          <p className="text-xs font-medium tracking-[0.24em] text-amber-200/80 uppercase">
            Interactive Poetry Library
          </p>
          <h1 className="font-poetry mt-2 text-3xl font-normal tracking-wide text-slate-50 sm:text-5xl">
            Poems
          </h1>
          <p className="mt-3 max-w-2xl text-sm leading-relaxed text-slate-300/90 sm:text-base">
            Enter each poem stanza by stanza with curated study notes, imagery cues, and{" "}
            <span className="text-amber-100">Ask the Poem</span> literary guidance.
          </p>
        </header>

        <section aria-label="Available poems" className="mt-10 grid gap-6 sm:grid-cols-2">
          {POEMS.map((poem) => (
            <Link
              key={poem.slug}
              href={poem.routePath}
              className="group flex flex-col justify-between rounded-3xl border border-slate-300/15 bg-slate-950/60 p-6 shadow-2xl backdrop-blur-md transition duration-300 hover:border-amber-200/45 hover:bg-slate-900/75"
            >
              <div>
                <div className="flex items-center justify-between gap-2 text-xs text-slate-400">
                  <span className="tracking-[0.18em] uppercase">
                    {poem.metadata.author} · {poem.metadata.writtenYear}
                  </span>
                  <span className="rounded-full border border-slate-300/15 bg-slate-900/80 px-2.5 py-0.5 text-[11px] text-slate-300">
                    {poem.stanzas.length} stanzas
                  </span>
                </div>

                <h2 className="font-poetry mt-3 text-2xl font-normal text-slate-50 transition group-hover:text-amber-100">
                  {poem.metadata.title}
                </h2>

                <blockquote className="font-poetry mt-4 border-l border-amber-200/35 pl-3.5 text-sm leading-relaxed text-slate-300/90 italic">
                  {poem.openingLines.map((line) => (
                    <span key={line} className="block">
                      {line}
                    </span>
                  ))}
                </blockquote>

                <p className="mt-4 text-xs leading-relaxed text-slate-300/80 sm:text-sm">
                  {poem.summary}
                </p>
              </div>

              <div className="mt-6 flex items-center justify-between border-t border-slate-300/10 pt-4 text-xs">
                <div className="flex items-center gap-3 text-slate-400">
                  <span className="inline-flex items-center gap-1">
                    <BookOpen className="h-3.5 w-3.5" />
                    Study Guide
                  </span>
                  <span className="inline-flex items-center gap-1">
                    <Sparkles className="h-3.5 w-3.5" />
                    Ask the Poem
                  </span>
                </div>
                <span className="inline-flex items-center gap-1 font-medium text-amber-200 transition group-hover:translate-x-0.5">
                  <span>Enter Poem</span>
                  <ArrowRight className="h-3.5 w-3.5" />
                </span>
              </div>
            </Link>
          ))}
        </section>
      </div>
    </main>
  );
}
