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
  number: 1 | 2 | 3 | 4;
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

export const POEM_METADATA: PoemMetadata = {
  title: "Stopping by Woods on a Snowy Evening",
  author: "Robert Frost",
  writtenYear: 1922,
  writtenLocation: "Shaftsbury, Vermont",
  publishedFirst: "The New Republic (March 1923)",
  collection: "New Hampshire (1923)",
  form: "Four quatrains (linked to the Rubaiyat stanza pattern)",
  meter: "Iambic tetrameter",
  rhymePattern: "AABA BBCB CCDC DDDD",
  canonicalSource: "Poem-Stopping-by-Woods-on-a-Snowy-Evening Theme & Analysis.docx",
  textualVariants: [
    {
      line: 11,
      canonical: "The only other sound’s the sweep",
      variants:
        "Both Theme & Analysis.docx and the Poetry Catalog worksheet use the contraction \"sound’s\"; the line-wise explanation document omits the apostrophe (\"sounds\").",
    },
    {
      line: 13,
      canonical: "The woods are lovely, dark and deep,",
      variants:
        "Theme & Analysis.docx uses \"lovely, dark and deep,\"; the line-wise explanation adds an Oxford comma (\"lovely, dark, and deep,\"); the worksheet ends the line with a period (\"dark and deep.\").",
    },
  ],
  artisticContinuityNote:
    "The poem explicitly mentions \"my little horse\" and \"harness bells\", and leaves the village owner unseen (\"He will not see me stopping here\"). The accompanying Atlas 3D scenes render a winter rider on horseback pausing near the snowy road overlooking the distant village (Stanza 1), between the woods and frozen lake (Stanza 2), deep among the pines (Stanza 3), and travelling onward along the darkening trail (Stanza 4) as a visual interpretation of the poem.",
};

export const STANZAS: StanzaData[] = [
  {
    number: 1,
    id: "stanza-1",
    heading: "A Quiet, Unseen Pause",
    rhymeScheme: "AABA",
    lineRange: "Lines 1–4",
    imagePath: "/images/stopping-by-woods/stanzas/stanza-1/scene.png",
    placeholderCaption:
      "Winter dusk beside a snow-covered lane and wooden fence overlooking a distant glowing village and dark pine woods.",
    visualBriefSummary:
      "The solitary rider pauses on horseback beside the snowy woods at twilight while snow falls; a distant village glows warmly down the valley.",
    introduction:
      "The speaker begins in a hushed, reflective tone, pausing beside woods owned by someone who lives away in the village so he can watch the snowfall unobserved.",
    paraphrase:
      "The speaker believes he knows who owns the woods. Since the owner lives in the village, he won’t notice the speaker stopping to admire the snowy woods, allowing a peaceful pause without fear of being seen.",
    lines: [
      {
        lineNumber: 1,
        text: "Whose woods these are I think I know.",
        explanation:
          "The speaker opens calmly, believing he recognises whose land this is—showing he is passing through a familiar rural community rather than an unknown wilderness.",
        source: "Line Wise Expl.docx",
      },
      {
        lineNumber: 2,
        text: "His house is in the village though;",
        explanation:
          "Because the owner lives away in town, the speaker notes a separation between village life and this quiet wooded spot.",
        source: "Line Wise Expl.docx & Worksheet PDF",
      },
      {
        lineNumber: 3,
        text: "He will not see me stopping here",
        explanation:
          "Knowing the owner will not see him creates a quiet feeling of privacy or a slightly stolen pause—the speaker is not arriving on an errand, only stopping briefly.",
        source: "Line Wise Expl.docx & Worksheet PDF",
      },
      {
        lineNumber: 4,
        text: "To watch his woods fill up with snow.",
        explanation:
          "The speaker's sole purpose is looking: watching the woods steadily fill with falling snow, making the snowfall feel slow, peaceful, and absorbing.",
        source: "Theme & Analysis.docx & Line Wise Expl.docx",
      },
    ],
    vocabulary: [
      {
        term: "woods",
        definition: "A small forest; trees growing close together.",
        source: "Line Wise Expl.docx",
      },
      {
        term: "village",
        definition:
          "A small town where people live close by (where the owner's house sits).",
        source: "Line Wise Expl.docx & Worksheet PDF",
      },
    ],
    literaryDevices: [
      {
        name: "Alliteration",
        evidence: "“watch his woods”, “fill up with snow”",
        effect:
          "Soft repeated consonant and whispering 'w'/'th' sounds build a hushed, snowy atmosphere.",
        source: "Theme & Analysis.docx & Line Wise Expl.docx",
      },
      {
        name: "Visual Imagery",
        evidence: "“To watch his woods fill up with snow.”",
        effect:
          "Creates a clear, serene wintry image of snow steadily accumulating among the trees.",
        source: "Theme & Analysis.docx & Line Wise Expl.docx",
      },
      {
        name: "End-stopping",
        evidence: "End punctuation after lines 1–4 (., ;, line pause, .)",
        effect:
          "Reflects the speaker's deliberate pause and unhurried contemplation.",
        source: "Theme & Analysis.docx",
      },
    ],
    imagery: [
      {
        sense: "Visual",
        quote: "his woods fill up with snow",
        note: "Dark tree trunks and spaces gradually filling with white falling snow.",
        source: "Theme & Analysis.docx & Line Wise Expl.docx",
      },
    ],
    themes: ["Nature’s Allure", "Solitude and Reflection"],
    literalVsInterpretation: {
      literalFacts: [
        "The speaker thinks he knows who owns the woods.",
        "The owner's house is in the village, so the owner will not see him stopping.",
        "The speaker stops specifically to watch the woods fill with snow.",
      ],
      interpretations: [
        {
          claim: "Stealing a private pause outside social routine",
          note: "Naming the absent owner gives the stop a slightly private or 'stolen' quality, stepping briefly out of village life and normal time.",
          source: "Line Wise Expl.docx & Worksheet PDF",
        },
      ],
    },
    atmosphere: "Quiet, private, unhurried stillness.",
    connections:
      "Line 1's rhyme sound ('know / though / snow') sets up the pause, while the unrhymed third line ('here') links directly into Stanza 2's main rhyme ('queer / near / year').",
    takeaways: [
      "The speaker knows the area and is not lost, yet seeks quiet solitude away from the village.",
      "The stop has no practical errand—its pleasure is simply watching the snowfall.",
    ],
    suggestedQuestions: [
      "Why does the speaker mention that the owner's house is in the village?",
      "What mood do the sounds in Stanza 1 create?",
      "Is the speaker trespassing or stealing anything here?",
    ],
  },
  {
    number: 2,
    id: "stanza-2",
    heading: "Between Woods and Frozen Lake",
    rhymeScheme: "BBCB",
    lineRange: "Lines 5–8",
    imagePath: "/images/stopping-by-woods/stanzas/stanza-2/scene.png",
    placeholderCaption:
      "Deep winter twilight between dark snowy woods and a wide frozen lake, with no farmhouse in sight.",
    visualBriefSummary:
      "A wider view reveals the isolated stopping place wedged between dense woods and a frozen lake under deep winter darkness, far from any farmhouse.",
    introduction:
      "Attention shifts from the absent owner to the little horse, revealing how remote, cold, and dark this stopping place truly is.",
    paraphrase:
      "The speaker imagines his horse is puzzled by the sudden stop in such a remote spot far from any farmhouse, standing between the woods and a frozen lake on the darkest night of the year.",
    lines: [
      {
        lineNumber: 5,
        text: "My little horse must think it queer",
        explanation:
          "The speaker imagines what his horse is thinking—treating the animal as a puzzled observer who expects travel to follow practical habits.",
        source: "Theme & Analysis.docx & Line Wise Expl.docx",
      },
      {
        lineNumber: 6,
        text: "To stop without a farmhouse near",
        explanation:
          "Stopping away from a farmhouse—a place associated with warmth, light, and safety—makes the pause look unreasonable from an everyday point of view.",
        source: "Line Wise Expl.docx & Worksheet PDF",
      },
      {
        lineNumber: 7,
        text: "Between the woods and frozen lake",
        explanation:
          "Places the traveller on a narrow strip bordered by two cold expanses: dark trees on one side and an icy lake on the other.",
        source: "Line Wise Expl.docx",
      },
      {
        lineNumber: 8,
        text: "The darkest evening of the year.",
        explanation:
          "Heightens the cold, heavy darkness of the moment—whether referring to the winter solstice or simply a night that feels unusually dark.",
        source: "Line Wise Expl.docx & Worksheet PDF",
      },
    ],
    vocabulary: [
      {
        term: "queer",
        definition: "Strange, odd, or unusual (older usage in the poem).",
        source: "Line Wise Expl.docx & Worksheet PDF",
      },
      {
        term: "farmhouse",
        definition: "A home on a farm, associated with warmth, light, and safety.",
        source: "Line Wise Expl.docx",
      },
      {
        term: "frozen",
        definition: "Turned to ice because of cold winter weather.",
        source: "Line Wise Expl.docx",
      },
    ],
    literaryDevices: [
      {
        name: "Personification",
        evidence: "“My little horse must think it queer”",
        effect:
          "Gives human thought and judgment to the horse, turning it into a voice of ordinary practical sense.",
        source: "Theme & Analysis.docx & Line Wise Expl.docx",
      },
      {
        name: "Enjambment",
        evidence: "Lines 5–7 flow without end punctuation into line 8",
        effect:
          "Carries the thought smoothly across lines, mirroring the speaker's drifting attention.",
        source: "Theme & Analysis.docx",
      },
      {
        name: "Contrast & Sound Shift",
        evidence: "“without a farmhouse near” vs. “woods and frozen lake” ('k'/'qu' sounds)",
        effect:
          "Contrasts expected human shelter with cold isolation; sharper consonant sounds ('queer', 'lake', 'darkest') heighten tension.",
        source: "Theme & Analysis.docx & Line Wise Expl.docx",
      },
    ],
    imagery: [
      {
        sense: "Visual",
        quote: "Between the woods and frozen lake / The darkest evening of the year.",
        note: "Stark winter twilight framing dark woods, pale ice, and deep cold.",
        source: "Theme & Analysis.docx & Line Wise Expl.docx",
      },
    ],
    themes: ["Solitude and Reflection", "Nature’s Allure"],
    literalVsInterpretation: {
      literalFacts: [
        "There is no farmhouse near where they have stopped.",
        "They are positioned between the woods and a frozen lake on 'the darkest evening of the year'.",
      ],
      interpretations: [
        {
          claim: "The horse as ordinary common sense",
          note: "Readers often view the horse as representing practical routine and habit—expecting a stop only where there is a destination or farmhouse.",
          source: "Line Wise Expl.docx & Worksheet PDF",
        },
        {
          claim: "Winter solstice or emotional heaviness",
          note: "The worksheet notes 'the darkest evening of the year' may mean the winter solstice or a night that simply feels darkest; the line-wise analysis notes darkness can hint at tiredness, loneliness, or mystery even though sadness is never stated.",
          source: "Line Wise Expl.docx & Worksheet PDF",
        },
      ],
    },
    atmosphere: "Cold, isolated, mysterious, and slightly uneasy.",
    connections:
      "Continues the 'here' rhyme from Stanza 1 ('queer / near / year') and introduces the horse's perspective that leads directly to its bell-shake in Stanza 3.",
    takeaways: [
      "The setting is isolated between two cold natural spaces with no human shelter nearby.",
      "The horse's imagined puzzlement highlights how unusual the speaker's pause is.",
    ],
    suggestedQuestions: [
      "What does the horse's point of view add to the poem?",
      "What might 'the darkest evening of the year' mean?",
      "Why does the speaker notice there is no farmhouse near?",
    ],
  },
  {
    number: 3,
    id: "stanza-3",
    heading: "Harness Bells and the Hush of Snow",
    rhymeScheme: "CCDC",
    lineRange: "Lines 9–12",
    imagePath: "/images/stopping-by-woods/stanzas/stanza-3/scene.png",
    placeholderCaption:
      "The little horse shakes its brass harness bells in the softly drifting wind and feather-light snow.",
    visualBriefSummary:
      "A closer view of the little horse tossing its head so its brass harness bells chime against the quiet woodland and gentle diagonal snowfall.",
    introduction:
      "The horse breaks the silence by shaking its harness bells, momentarily waking the speaker from his daydream before soft winter quiet returns.",
    paraphrase:
      "The horse shakes its harness bells as if asking whether they have stopped by mistake. Aside from those bells, the only sounds are the gentle sweep of wind and soft falling snowflakes.",
    lines: [
      {
        lineNumber: 9,
        text: "He gives his harness bells a shake",
        explanation:
          "The horse physically shakes the bells attached to its harness straps—the sudden bright sound cuts across the stillness like a gentle alarm.",
        source: "Line Wise Expl.docx & Worksheet PDF",
      },
      {
        lineNumber: 10,
        text: "To ask if there is some mistake.",
        explanation:
          "The speaker treats the bell-shake as a polite question from the horse, pulling his mind back toward the unfinished journey.",
        source: "Theme & Analysis.docx & Line Wise Expl.docx",
      },
      {
        lineNumber: 11,
        text: "The only other sound’s the sweep",
        explanation:
          "Once the bells fall quiet, the surrounding silence returns so completely that even the faint movement of winter air becomes audible.",
        source: "Line Wise Expl.docx & Worksheet PDF",
      },
      {
        lineNumber: 12,
        text: "Of easy wind and downy flake.",
        explanation:
          "Soft 'easy wind' and feather-light ('downy') snowflakes hush the world, magnifying the speaker's inner thoughts.",
        source: "Theme & Analysis.docx & Line Wise Expl.docx",
      },
    ],
    vocabulary: [
      {
        term: "harness bells",
        definition: "Bells on the leather straps that hitch the horse to the vehicle.",
        source: "Line Wise Expl.docx & Worksheet PDF",
      },
      {
        term: "sweep",
        definition: "A smooth, continuous moving sound or motion.",
        source: "Line Wise Expl.docx & Worksheet PDF",
      },
      {
        term: "downy",
        definition: "Soft and light, like fine bird feathers (down).",
        source: "Line Wise Expl.docx & Worksheet PDF",
      },
      {
        term: "flake",
        definition: "A small piece of snow (snowflake).",
        source: "Line Wise Expl.docx & Worksheet PDF",
      },
    ],
    literaryDevices: [
      {
        name: "Onomatopoeia & Sound Imagery",
        evidence: "“shake” and “sweep”",
        effect:
          "Imitates the crisp chime of bells followed by the soft brushing hush of wind and snow.",
        source: "Theme & Analysis.docx & Line Wise Expl.docx",
      },
      {
        name: "Personification",
        evidence: "“To ask if there is some mistake.”",
        effect:
          "Presents the horse's bell-shake as a gentle, concerned spoken question.",
        source: "Theme & Analysis.docx",
      },
      {
        name: "Alliteration & Euphony",
        evidence: "“The only other sound’s the sweep”",
        effect:
          "Repeated soft 's' sounds create gentle, soothing musicality matching the calm snowfall.",
        source: "Theme & Analysis.docx",
      },
    ],
    imagery: [
      {
        sense: "Auditory",
        quote: "harness bells a shake / the sweep / Of easy wind",
        note: "Sharp metallic bell chime contrasted with whisper-quiet wind.",
        source: "Theme & Analysis.docx & Line Wise Expl.docx",
      },
      {
        sense: "Tactile / Atmospheric",
        quote: "easy wind and downy flake",
        note: "Feather-soft snowflakes drifting without harshness.",
        source: "Line Wise Expl.docx & Worksheet PDF",
      },
    ],
    themes: ["Solitude and Reflection", "Desire vs. Duty"],
    literalVsInterpretation: {
      literalFacts: [
        "The horse shakes its harness bells.",
        "Besides the bells, the only sound is the sweep of gentle wind and falling snowflakes.",
      ],
      interpretations: [
        {
          claim: "Harness bells as the voice of time and duty",
          note: "Readers interpret the bells as a gentle reminder of the world of work, schedules, and forward travel calling the speaker back from daydreaming.",
          source: "Line Wise Expl.docx & Worksheet PDF",
        },
      ],
    },
    atmosphere: "Deeply serene silence briefly interrupted by a gentle reminder of duty.",
    connections:
      "Picks up the 'lake' rhyme from Stanza 2 ('shake / mistake / flake'), while 'sweep' links into the final 'DDDD' stanza.",
    takeaways: [
      "Auditory imagery makes the silence feel vast—no human voices exist here, only bells, wind, and snow.",
      "The horse's bell-shake introduces the pull of responsibility before the speaker voices it in Stanza 4.",
    ],
    suggestedQuestions: [
      "Why do the harness bells matter in such a quiet scene?",
      "What poetic devices create the calm sound of Lines 11–12?",
      "How does the horse act as a voice of duty here?",
    ],
  },
  {
    number: 4,
    id: "stanza-4",
    heading: "Promises to Keep",
    rhymeScheme: "DDDD",
    lineRange: "Lines 13–16",
    imagePath: "/images/stopping-by-woods/stanzas/stanza-4/scene.png",
    placeholderCaption:
      "Dark, deep snowy woods beside the open winter road stretching forward into the evening.",
    visualBriefSummary:
      "The traveller looks once more toward the alluring dark woods before guiding the horse and sleigh forward along the long snowy road toward distant obligations.",
    introduction:
      "In the closing stanza, the speaker acknowledges the deep beauty of the woods, then turns on the word 'But' toward responsibility and the road ahead.",
    paraphrase:
      "The speaker finds the woods deeply attractive and mysterious, yet remembers his commitments and duties. He must continue travelling many miles before he can rest—both literally at the end of his trip and possibly metaphorically.",
    lines: [
      {
        lineNumber: 13,
        text: "The woods are lovely, dark and deep,",
        explanation:
          "Three simple adjectives hold two feelings together: 'lovely' expresses clear attraction, while 'dark' and 'deep' add mystery and depth that could hold the traveller indefinitely.",
        source: "Theme & Analysis.docx & Line Wise Expl.docx",
      },
      {
        lineNumber: 14,
        text: "But I have promises to keep,",
        explanation:
          "The pivot word 'But' turns the entire poem from desire toward obligation—'promises' can include family, work, or personal commitments without naming them.",
        source: "Line Wise Expl.docx & Worksheet PDF",
      },
      {
        lineNumber: 15,
        text: "And miles to go before I sleep,",
        explanation:
          "Literally expresses the real distance remaining before the traveller reaches home and rests after the journey.",
        source: "Line Wise Expl.docx & Worksheet PDF",
      },
      {
        lineNumber: 16,
        text: "And miles to go before I sleep.",
        explanation:
          "Repeating the line sounds like the speaker steadying himself, like a fading echo, or like the steady rhythm of travel starting again.",
        source: "Line Wise Expl.docx & Worksheet PDF",
      },
    ],
    vocabulary: [
      {
        term: "promises",
        definition: "Commitments, duties, or responsibilities that must be fulfilled.",
        source: "Line Wise Expl.docx & Worksheet PDF",
      },
    ],
    literaryDevices: [
      {
        name: "Repetition",
        evidence: "“And miles to go before I sleep,” (lines 15–16)",
        effect:
          "Emphasises distance, steady self-reminder, and commitment to duty over lingering.",
        source: "Theme & Analysis.docx & Line Wise Expl.docx",
      },
      {
        name: "Contrast",
        evidence: "“lovely” vs. “dark and deep”; desire to stay vs. “promises to keep”",
        effect:
          "Shows the woods are simultaneously comforting and mysterious, and highlights the real tension between beauty and obligation.",
        source: "Theme & Analysis.docx & Line Wise Expl.docx",
      },
      {
        name: "Closed Rhyme (DDDD) & Tone Shift",
        evidence: "deep / keep / sleep / sleep",
        effect:
          "Locks the poem into finality, shifting from dreamy observation to solemn resolve.",
        source: "Theme & Analysis.docx & Line Wise Expl.docx",
      },
    ],
    imagery: [
      {
        sense: "Visual",
        quote: "lovely, dark and deep",
        note: "Inviting yet shadowy woodland depth juxtaposed against the remaining miles of road.",
        source: "Line Wise Expl.docx & Worksheet PDF",
      },
    ],
    themes: ["Desire vs. Duty", "Mortality and Purpose"],
    literalVsInterpretation: {
      literalFacts: [
        "The speaker calls the woods 'lovely, dark and deep'.",
        "He states he has 'promises to keep' and 'miles to go before I sleep'.",
        "The poem never explicitly says the speaker is dying.",
      ],
      interpretations: [
        {
          claim: "Woods as escape or temptation",
          note: "Because the woods are both 'lovely' and 'dark and deep', readers often see them as an inviting escape from daily responsibilities.",
          source: "Line Wise Expl.docx & Worksheet PDF",
        },
        {
          claim: "Literal rest vs. mortality ('sleep' and 'miles')",
          note: "First and literally, 'sleep' is rest at the end of a long trip (Worksheet PDF & Line Wise Expl.docx). Many readers also interpret 'miles' as life's journey and 'sleep' as death—a final rest—while keeping in mind the poem never states death outright.",
          source: "Theme & Analysis.docx, Line Wise Expl.docx & Worksheet PDF",
        },
      ],
    },
    atmosphere: "Peaceful yet melancholic; solemn, quiet determination.",
    connections:
      "Completes the 'sweep' rhyme from Stanza 3 and resolves the chain-rhyme pull into a firm closed quatrain (DDDD).",
    takeaways: [
      "The word 'But' marks the central decision between lingering in beauty and honouring commitments.",
      "The speaker leaves without resentment—he values the woods yet chooses to keep moving forward.",
    ],
    suggestedQuestions: [
      "What does 'sleep' mean literally versus symbolically in the last two lines?",
      "Why does Frost repeat the final line identically?",
      "How does the word 'But' change the poem's direction?",
    ],
  },
];
