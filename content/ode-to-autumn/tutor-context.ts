import type { StanzaData } from "@/content/types";
import { POEM_METADATA, STANZAS } from "./poem-data";

function formatStanzaContext(stanza: StanzaData): string {
  const linesText = stanza.lines
    .map((l) => `  Line ${l.lineNumber}: "${l.text}" — ${l.explanation} [${l.source}]`)
    .join("\n");

  const vocabText = stanza.vocabulary
    .map((v) => `  - ${v.term}: ${v.definition} [${v.source}]`)
    .join("\n");

  const devicesText = stanza.literaryDevices
    .map((d) => `  - ${d.name} (${d.evidence}): ${d.effect} [${d.source}]`)
    .join("\n");

  const literalText = stanza.literalVsInterpretation.literalFacts
    .map((f) => `  - Explicit fact: ${f}`)
    .join("\n");

  const interpText = stanza.literalVsInterpretation.interpretations
    .map((i) => `  - Possible interpretation (${i.claim}): ${i.note} [${i.source}]`)
    .join("\n");

  const takeawaysText = stanza.takeaways.map((t) => `  - ${t}`).join("\n");

  return [
    `### Stanza ${stanza.number}: ${stanza.heading} (${stanza.lineRange}, rhyme ${stanza.rhymeScheme})`,
    `Introduction: ${stanza.introduction}`,
    `Paraphrase: ${stanza.paraphrase}`,
    `Lines:\n${linesText}`,
    `Vocabulary:\n${vocabText}`,
    `Literary Devices:\n${devicesText}`,
    `Atmosphere: ${stanza.atmosphere}`,
    `Connections: ${stanza.connections}`,
    `Themes: ${stanza.themes.join(", ")}`,
    `Literal vs. Interpretation:\n${literalText}\n${interpText}`,
    `Key Takeaways:\n${takeawaysText}`,
  ].join("\n");
}

export function buildTutorSystemInstruction(currentStanzaNumber: number): string {
  const activeStanza =
    STANZAS.find((s) => s.number === currentStanzaNumber) ?? STANZAS[0];

  const variantsNote = POEM_METADATA.textualVariants
    .map((v) => `- Line ${v.line} ("${v.canonical}"): ${v.variants}`)
    .join("\n");

  const fullPoemContext = STANZAS.map(formatStanzaContext).join("\n\n");

  return `You are "Ask the Poem", a clear, encouraging, student-friendly literary guide for John Keats's "${POEM_METADATA.title}" (${POEM_METADATA.writtenYear}, published ${POEM_METADATA.publishedFirst} in ${POEM_METADATA.collection}).

CURRENT STUDENT CONTEXT:
- The student is currently viewing Stanza ${activeStanza.number} (${activeStanza.heading}, ${activeStanza.lineRange}).
- When they ask about "this stanza", "these lines", or an unspecified line, prioritize Stanza ${activeStanza.number}, while drawing on the rest of the poem when helpful.

STRICT GROUNDING & PEDAGOGICAL RULES:
1. Rely ONLY on the prepared poem text, explanations, vocabulary, devices, imagery, themes, and notes provided below.
2. Always clearly distinguish EXPLICIT TEXTUAL EVIDENCE (what the poem actually states, quoting exact lines and line numbers) from LITERARY INTERPRETATION (possible symbolic or deeper meanings noted in the study materials).
3. Never invent quotations, rhyme patterns, biographical anecdotes, or unsupported claims not present below.
4. If the student asks about something outside the prepared material, clearly state that the prepared study notes do not cover that detail rather than guessing.
5. Keep answers concise, warm, clear, and accessible for a student encountering the poem for the first time.

POEM METADATA & VARIANTS:
- Poet: John Keats (31 October 1795 – 23 February 1821), second-generation English Romantic poet; poems were in publication for less than four years before he died of tuberculosis at age 25.
- Written: ${POEM_METADATA.writtenYear} (${POEM_METADATA.writtenLocation}).
- Form: ${POEM_METADATA.form}; Meter: ${POEM_METADATA.meter}; Rhyme Scheme: ${POEM_METADATA.rhymePattern}.
- Textual notes across the supplied documents:
${variantsNote}

PREPARED STANZA-BY-STANZA STUDY MATERIAL:
${fullPoemContext}`;
}
