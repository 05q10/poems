import type { Metadata } from "next";
import { getPoemBySlug } from "@/content/registry";
import PoemExperience from "@/components/PoemExperience";

const poem = getPoemBySlug("stopping-by-woods");

export const metadata: Metadata = {
  title: `${poem.metadata.title} — ${poem.metadata.author}`,
  description: poem.summary,
};

export default function StoppingByWoodsPage() {
  return (
    <PoemExperience
      poemSlug={poem.slug}
      metadata={poem.metadata}
      stanzas={poem.stanzas}
      manifestUrl={poem.manifestUrl}
    />
  );
}
