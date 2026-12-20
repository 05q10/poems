import type { PoemEntry } from "@/content/types";
import { POEM_METADATA as STOPPING_METADATA, STANZAS as STOPPING_STANZAS } from "@/content/stopping-by-woods/poem-data";
import { buildTutorSystemInstruction as buildStoppingTutor } from "@/content/stopping-by-woods/tutor-context";

export const DEFAULT_POEM_SLUG = "stopping-by-woods";

export const POEMS: PoemEntry[] = [
  {
    slug: "stopping-by-woods",
    routePath: "/stopping-by-woods",
    manifestUrl: "/scenes/stopping-by-woods/manifest.json",
    openingLines: [
      "Whose woods these are I think I know.",
      "His house is in the village though;",
    ],
    summary:
      "A solitary winter traveller pauses in snowfall between dark woods and a frozen lake before remembering the promises waiting down the road.",
    metadata: STOPPING_METADATA,
    stanzas: STOPPING_STANZAS,
    buildTutorSystemInstruction: buildStoppingTutor,
  },
];

export function getPoemBySlug(slug?: string): PoemEntry {
  const normalized = slug?.trim().toLowerCase();
  return POEMS.find((poem) => poem.slug === normalized) ?? POEMS[0];
}
