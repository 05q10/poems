export interface LineExplanation {
  lineNumber: number;
  text: string;
  explanation: string;
  source: string;
}

export interface VocabularyItem {
  term: string;
  definition: string;
  source: string;
}

export interface LiteraryDevice {
  name: string;
  evidence: string;
  effect: string;
  source: string;
}

export interface SensoryDetail {
  sense: "Visual" | "Auditory" | "Tactile / Atmospheric";
  quote: string;
  note: string;
  source: string;
}

export interface LiteralVsInterpretation {
  literalFacts: string[];
  interpretations: {
    claim: string;
    note: string;
    source: string;
  }[];
}

export interface StanzaData {
  number: number;
  id: string;
  heading: string;
  rhymeScheme: string;
  lineRange: string;
  imagePath: string;
  placeholderCaption: string;
  visualBriefSummary: string;
  introduction: string;
  paraphrase: string;
  lines: LineExplanation[];
  vocabulary: VocabularyItem[];
  literaryDevices: LiteraryDevice[];
  imagery: SensoryDetail[];
  themes: string[];
  literalVsInterpretation: LiteralVsInterpretation;
  atmosphere: string;
  connections: string;
  takeaways: string[];
  suggestedQuestions: string[];
}

export interface PoemMetadata {
  title: string;
  author: string;
  writtenYear: number;
  writtenLocation: string;
  publishedFirst: string;
  collection: string;
  form: string;
  meter: string;
  rhymePattern: string;
  canonicalSource: string;
  textualVariants: {
    line: number;
    canonical: string;
    variants: string;
  }[];
  artisticContinuityNote: string;
}

export interface PoemEntry {
  slug: string;
  routePath: string;
  manifestUrl?: string;
  openingLines: string[];
  summary: string;
  metadata: PoemMetadata;
  stanzas: StanzaData[];
  buildTutorSystemInstruction: (currentStanzaNumber: number) => string;
}
