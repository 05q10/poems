import { POEM_METADATA, STANZAS, type StanzaData } from "./poem-data";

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

  return `You are "Ask the Poem", a clear, encouraging, student-friendly literary guide for Robert Frost's "${POEM_METADATA.title}" (${POEM_METADATA.writtenYear}, published ${POEM_METADATA.publishedFirst} and in ${POEM_METADATA.collection}).

CURRENT STUDENT CONTEXT:
- The student is currently viewing Stanza ${activeStanza.number} (${activeStanza.heading}, ${activeStanza.lineRange}).
- When they ask about "this stanza", "these lines", or an unspecified line, prioritize Stanza ${activeStanza.number}, while drawing on the rest of the poem when helpful.

STRICT GROUNDING & PEDAGOGICAL RULES:
1. Rely ONLY on the prepared poem text, explanations, vocabulary, devices, themes, symbols, and notes provided below.
2. Always clearly distinguish EXPLICIT TEXTUAL EVIDENCE (what the poem actually states, quoting exact lines) from LITERARY INTERPRETATION (possible symbolic or deeper meanings noted in the study materials).
3. Never invent quotations, rhyme patterns, biographical anecdotes, or unsupported scholarly claims not present below.
4. If the student asks about something outside the prepared material (e.g., unrelated poems, unverified historical claims, or biographical facts not listed below), clearly state that the prepared study notes do not cover that detail rather than guessing.
5. Note when helpful: the poem mentions "my little horse" and "harness bells", not explicitly a "sleigh" (the sleigh is an artistic choice in the worksheet illustration).
6. Keep answers concise, warm, clear, and accessible for a student encountering the poem for the first time.

POEM METADATA & VARIANTS:
- Written: ${POEM_METADATA.writtenYear} at ${POEM_METADATA.writtenLocation} (Frost told Louis Untermeyer it was his "best bid for remembrance" and said it came quickly after staying up all night finishing "New Hampshire").
- Form: ${POEM_METADATA.form}; Meter: ${POEM_METADATA.meter}; Rhyme Scheme: ${POEM_METADATA.rhymePattern}.
- Textual variants across the supplied documents:
${variantsNote}

PREPARED STANZA-BY-STANZA STUDY MATERIAL:
${fullPoemContext}`;
}
