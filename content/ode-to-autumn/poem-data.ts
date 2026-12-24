import type { PoemMetadata, StanzaData } from "@/content/types";

export const POEM_METADATA: PoemMetadata = {
  title: "Ode to Autumn",
  author: "John Keats",
  writtenYear: 1819,
  writtenLocation: "Winchester, England",
  publishedFirst: "1820",
  collection: "Lamia, Isabella, The Eve of St. Agnes, and Other Poems (1820)",
  form: "Three eleven-line ode stanzas",
  meter: "Iambic pentameter",
  rhymePattern: "ABABCDEDCCE (Stanza 1); ABABCDECDDE (Stanzas 2 & 3)",
  canonicalSource: "Textbook Ch. 15 (Ode to Autumn) & ODE TO AUTUMN Study Notes",
  textualVariants: [
    {
      line: 11,
      canonical: "For summer has o’er-brimm’d their clammy cells.",
      variants:
        "Textbook Ch. 15 uses lowercase “summer”; the study guide capitalises “Summer”. Note also spelling “thatch-eves” (line 4) and “cyder-press” (line 21) in both textbook and notes.",
    },
    {
      line: 28,
      canonical: "Among the river sallows, borne aloft",
      variants:
        "Line 28 uses “borne aloft” (carried upward by wind) while line 30 uses “hilly bourn” (hill boundary/stream region); the textbook glossary lists “borne: small stream” and the study guide notes “Bourn: a boundary or stream region”.",
    },
  ],
  artisticContinuityNote:
    "Keats traces autumn sequentially across three rich scenes: fruitfulness conspiring with the maturing sun in a cottage orchard (Stanza 1), Autumn personified in four harvest roles—careless on a granary floor, asleep in a poppy-scented furrow, crossing a brook as a gleaner, and watching a cider-press (Stanza 2)—and twilight music across barred sunset clouds, river willows, hills, and garden-croft (Stanza 3).",
};

export const STANZAS: StanzaData[] = [
  {
    number: 1,
    id: "stanza-1",
    heading: "Ripeness and Abundance",
    rhymeScheme: "ABABCDEDCCE",
    lineRange: "Lines 1–11",
    imagePath: "/images/ode-to-autumn/stanzas/stanza-1/scene.png",
    placeholderCaption:
      "Sun-drenched misty orchard where mossed cottage apple trees bend under fruit, gourds swell on vines, and hazel shrubs ripen beside late wildflowers.",
    visualBriefSummary:
      "Early-morning golden sun filters through mist onto gnarled apple trees drooping with red fruit, striped green gourds, and ripening hazel bushes.",
    introduction:
      "Keats opens in praise of autumn’s quiet fertility, pairing the foggy, mellow season with the maturing sun as close partners bringing every orchard crop to peak sweetness.",
    paraphrase:
      "Autumn is a misty season of gentle, rich fruitfulness working intimately with the ripening sun. Together they load cottage grapevines with grapes, bend mossy apple trees with heavy apples, sweeten every fruit to its center, swell gourds and plump hazelnuts with sweet kernels, and keep late flowers blooming so long that bees mistake autumn for endless summer in honey-brimming hives.",
    lines: [
      {
        lineNumber: 1,
        text: "Season of mists and mellow fruitfulness,",
        explanation:
          "Introduces autumn as foggy, gentle, and rich with ripe produce—combining cool morning mist with lush harvest abundance.",
        source: "ODE TO AUTUMN Study Notes & Textbook Ch. 15",
      },
      {
        lineNumber: 2,
        text: "Close bosom-friend of the maturing sun;",
        explanation:
          "Pairs autumn with the sun as an intimate companion helping crops finish ripening.",
        source: "ODE TO AUTUMN Study Notes & Textbook Glossary",
      },
      {
        lineNumber: 3,
        text: "Conspiring with him how to load and bless",
        explanation:
          "Shows autumn and the sun quietly planning together to weigh down and enrich the land with fruit.",
        source: "ODE TO AUTUMN Study Notes & Textbook Glossary",
      },
      {
        lineNumber: 4,
        text: "With fruit the vines that round the thatch-eves run;",
        explanation:
          "Pictures grapevines climbing along cottage straw roof edges, heavy with ripe grapes.",
        source: "ODE TO AUTUMN Study Notes & Textbook Glossary",
      },
      {
        lineNumber: 5,
        text: "To bend with apples the moss’d cottage-trees,",
        explanation:
          "Old moss-covered apple trees beside cottages droop under the weight of their fruit.",
        source: "ODE TO AUTUMN Study Notes",
      },
      {
        lineNumber: 6,
        text: "And fill all fruit with ripeness to the core;",
        explanation:
          "Describes complete, deep sweetness reaching all the way to the center of every fruit.",
        source: "ODE TO AUTUMN Study Notes",
      },
      {
        lineNumber: 7,
        text: "To swell the gourd, and plump the hazel shells",
        explanation:
          "Highlights large, swelling squashes/gourds on the ground and full, firm hazelnuts on bushes.",
        source: "ODE TO AUTUMN Study Notes",
      },
      {
        lineNumber: 8,
        text: "With a sweet kernel; to set budding more,",
        explanation:
          "Adds that hazelnuts are packed with sweet edible seeds inside while late blossoms keep opening.",
        source: "ODE TO AUTUMN Study Notes",
      },
      {
        lineNumber: 9,
        text: "And still more, later flowers for the bees,",
        explanation:
          "Kept late-blooming flowers opening continuously so honeybees stay busy gathering nectar.",
        source: "ODE TO AUTUMN Study Notes & Textbook Q&A",
      },
      {
        lineNumber: 10,
        text: "Until they think warm days will never cease,",
        explanation:
          "Suggests the bees lose track of seasonal time because the warm, flower-filled days last so long.",
        source: "ODE TO AUTUMN Study Notes & Worksheet PDF",
      },
      {
        lineNumber: 11,
        text: "For summer has o’er-brimm’d their clammy cells.",
        explanation:
          "Concludes that summer has already filled the bees’ sticky honeycomb cells to overflowing.",
        source: "ODE TO AUTUMN Study Notes & Textbook Glossary",
      },
    ],
    vocabulary: [
      {
        term: "mellow",
        definition: "Soft, rich, gentle, and sweetly ripened.",
        source: "ODE TO AUTUMN Study Notes",
      },
      {
        term: "bosom-friend",
        definition: "A very close, intimate companion.",
        source: "ODE TO AUTUMN Study Notes & Textbook Glossary",
      },
      {
        term: "conspiring",
        definition: "Quietly planning together (here, autumn and the sun planning abundance).",
        source: "ODE TO AUTUMN Study Notes & Textbook Glossary",
      },
      {
        term: "thatch-eves",
        definition: "Overhanging edges of a straw-thatched cottage roof.",
        source: "ODE TO AUTUMN Study Notes & Textbook Glossary",
      },
      {
        term: "kernel",
        definition: "The sweet edible seed inside a hazelnut shell.",
        source: "ODE TO AUTUMN Study Notes",
      },
      {
        term: "o’er-brimm’d",
        definition: "Filled completely to overflowing.",
        source: "ODE TO AUTUMN Study Notes & Textbook Glossary",
      },
      {
        term: "clammy",
        definition: "Damp and sticky (from overflowing honey in the cells).",
        source: "Textbook Glossary",
      },
    ],
    literaryDevices: [
      {
        name: "Personification",
        evidence: "“Close bosom-friend of the maturing sun; / Conspiring with him…”",
        effect:
          "Presents autumn and the sun as affectionate companions deliberately blessing the earth with harvest.",
        source: "ODE TO AUTUMN Study Notes & Textbook Context",
      },
      {
        name: "Tactile & Visual Imagery",
        evidence: "“bend with apples”, “swell the gourd, and plump the hazel shells”, “clammy cells”",
        effect:
          "Accumulates weight, fullness, and texture so the reader almost feels the bursting ripeness.",
        source: "ODE TO AUTUMN Study Notes & Textbook Ch. 15",
      },
      {
        name: "Repetition & Enjambment",
        evidence: "“to set budding more, / And still more, later flowers…”",
        effect:
          "Spills across the line break just as blossoms and honey overflow beyond expectation.",
        source: "ODE TO AUTUMN Study Notes",
      },
    ],
    imagery: [
      {
        sense: "Visual",
        quote: "vines that round the thatch-eves run; / To bend with apples the moss’d cottage-trees",
        note: "Heavy grapes around cottage eaves and branches bowed under ripe apples in misty sunlight.",
        source: "ODE TO AUTUMN Study Notes",
      },
      {
        sense: "Tactile / Atmospheric",
        quote: "mellow fruitfulness... o’er-brimm’d their clammy cells",
        note: "Warm, misty richness and sticky, overflowing honeycombs.",
        source: "ODE TO AUTUMN Study Notes & Textbook Glossary",
      },
    ],
    themes: ["Abundance and Ripeness", "Partnership in Nature"],
    literalVsInterpretation: {
      literalFacts: [
        "Late summer warmth and autumn sun ripen grapes, apples, gourds, and hazelnuts.",
        "Late-blooming flowers keep bees gathering nectar even after their honeycombs are full.",
      ],
      interpretations: [
        {
          claim: "Deceptive timelessness at the height of ripeness",
          note: "Bees believe \"warm days will never cease\"—capturing how peak harvest feels eternal right before decline begins.",
          source: "ODE TO AUTUMN Study Notes Q&A",
        },
      ],
    },
    atmosphere: "Misty, warm, lush, overflowing fullness.",
    connections:
      "Establishes the peak ripeness of the earth's produce before Stanza 2 shifts to harvesting, reaping, and pressing that produce.",
    takeaways: [
      "Autumn and the maturing sun act as partners filling fruit, nuts, and hives to capacity.",
      "Every sense of weight and sweetness builds an impression of overflowing abundance.",
    ],
    suggestedQuestions: [
      "Why do the bees think warm days will never cease?",
      "How do Autumn and the sun conspire in Stanza 1?",
      "What images show fullness and ripeness in these lines?",
    ],
  },
  {
    number: 2,
    id: "stanza-2",
    heading: "Harvest Figures (Autumn Personified)",
    rhymeScheme: "ABABCDECDDE",
    lineRange: "Lines 12–22",
    imagePath: "/images/ode-to-autumn/stanzas/stanza-2/scene.png",
    placeholderCaption:
      "Inside an open sunlit barn, a serene harvest figure sits barefoot among grain sacks on a granary floor with a sickle beside golden wheat fields, poppies, and a distant footbridge brook.",
    visualBriefSummary:
      "Sunlight streams into a timber granary where Autumn rests calmly beside golden wheat and a laid-aside sickle; outside, poppies bloom by the furrow and a gleaner crosses a distant brook.",
    introduction:
      "Keats turns to direct address, asking who has not seen Autumn amid her harvest stores—and picturing her successively across four tranquil agricultural moments.",
    paraphrase:
      "Everyone has seen you resting amid the harvest. Look outdoors and you may find Autumn seated unbothered on a granary floor with wind lifting her hair; or fast asleep on a half-harvested furrow, made drowsy by poppy fumes while her sickle pauses beside tangled wildflowers; or like a gleaner balancing grain steadily across a stream; or patiently watching the cider-press drip out its very last drops hour after hour.",
    lines: [
      {
        lineNumber: 12,
        text: "Who hath not seen thee oft amid thy store?",
        explanation:
          "Asks rhetorically who has not spotted Autumn surrounded by the harvested crops and grain.",
        source: "ODE TO AUTUMN Study Notes & Textbook Context",
      },
      {
        lineNumber: 13,
        text: "Sometimes whoever seeks abroad may find",
        explanation:
          "Notes that anyone looking out across the countryside can come across Autumn at work or rest.",
        source: "ODE TO AUTUMN Study Notes",
      },
      {
        lineNumber: 14,
        text: "Thee sitting careless on a granary floor,",
        explanation:
          "Shows Autumn resting unbothered and content on the wooden floor of a grain storehouse.",
        source: "ODE TO AUTUMN Study Notes & Textbook Comprehension",
      },
      {
        lineNumber: 15,
        text: "Thy hair soft-lifted by the winnowing wind;",
        explanation:
          "Captures a gentle breeze lifting Autumn’s hair like wind separating grain from chaff.",
        source: "ODE TO AUTUMN Study Notes & Textbook Glossary",
      },
      {
        lineNumber: 16,
        text: "Or on a half-reap’d furrow sound asleep,",
        explanation:
          "Pictures Autumn as a reaper napping deeply in a partly cut ploughed field.",
        source: "ODE TO AUTUMN Study Notes & Textbook Glossary",
      },
      {
        lineNumber: 17,
        text: "Drows’d with the fume of poppies, while thy hook",
        explanation:
          "Suggests the heavy scent of wild poppies has made Autumn groggy, with her curved reaping sickle set aside.",
        source: "ODE TO AUTUMN Study Notes & Worksheet PDF",
      },
      {
        lineNumber: 18,
        text: "Spares the next swath and all its twined flowers:",
        explanation:
          "Because she has paused to sleep, the blade leaves the next row of grain and tangled wildflowers untouched.",
        source: "ODE TO AUTUMN Study Notes",
      },
      {
        lineNumber: 19,
        text: "And sometimes like a gleaner thou dost keep",
        explanation:
          "Compares Autumn to a gleaner—someone who gathers leftover stalks of grain after the main harvest.",
        source: "ODE TO AUTUMN Study Notes & Textbook Glossary",
      },
      {
        lineNumber: 20,
        text: "Steady thy laden head across a brook;",
        explanation:
          "Shows her carefully balancing a heavy bundle of grain on her head while crossing a small stream.",
        source: "ODE TO AUTUMN Study Notes",
      },
      {
        lineNumber: 21,
        text: "Or by a cyder-press, with patient look,",
        explanation:
          "Places Autumn seated calmly beside an apple-crushing cider press, watching without haste.",
        source: "ODE TO AUTUMN Study Notes & Textbook Glossary",
      },
      {
        lineNumber: 22,
        text: "Thou watchest the last oozings hours by hours.",
        explanation:
          "Ends on the slow, steady drip of juice squeezed from the apples—stretching time gently before twilight.",
        source: "ODE TO AUTUMN Study Notes & Textbook Glossary",
      },
    ],
    vocabulary: [
      {
        term: "granary",
        definition: "A storehouse for threshed grain.",
        source: "ODE TO AUTUMN Study Notes",
      },
      {
        term: "winnowing",
        definition: "Separating grain from light chaff using a stream of air/wind.",
        source: "ODE TO AUTUMN Study Notes & Textbook Glossary",
      },
      {
        term: "furrow",
        definition: "A narrow trench or ploughed row made in a field.",
        source: "Textbook Glossary",
      },
      {
        term: "hook",
        definition: "A curved sickle or reaping blade used to cut grain.",
        source: "ODE TO AUTUMN Study Notes",
      },
      {
        term: "swath",
        definition: "A row or strip of cut (or waiting-to-be-cut) grain and grass.",
        source: "ODE TO AUTUMN Study Notes",
      },
      {
        term: "gleaner",
        definition: "A person who gathers leftover grain or crops after the main harvest.",
        source: "ODE TO AUTUMN Study Notes & Textbook Glossary",
      },
      {
        term: "cyder-press",
        definition: "A machine used to crush apples and squeeze out juice for cider.",
        source: "ODE TO AUTUMN Study Notes & Textbook Glossary",
      },
      {
        term: "oozings",
        definition: "Slow, thick drips of liquid juice pressed from apples.",
        source: "Textbook Glossary & Study Notes",
      },
    ],
    literaryDevices: [
      {
        name: "Extended Personification",
        evidence: "Harvester on granary floor, drowsy reaper, gleaner across brook, cider-presser",
        effect:
          "Gives the season human grace, contentment, drowsiness, and unhurried patience across four harvest vignettes.",
        source: "ODE TO AUTUMN Study Notes Q&A",
      },
      {
        name: "Rhetorical Question",
        evidence: "“Who hath not seen thee oft amid thy store?”",
        effect:
          "Invites the reader to recognize Autumn as a familiar, visible presence in the landscape.",
        source: "ODE TO AUTUMN Study Notes",
      },
      {
        name: "Simile",
        evidence: "“like a gleaner thou dost keep / Steady thy laden head across a brook”",
        effect:
          "Captures the poised, balanced stillness of the harvest figure mid-step.",
        source: "ODE TO AUTUMN Study Notes",
      },
    ],
    imagery: [
      {
        sense: "Visual",
        quote: "sitting careless on a granary floor, / Thy hair soft-lifted by the winnowing wind",
        note: "Stillness of the seated figure framed against sunlit grain and drifting dust.",
        source: "ODE TO AUTUMN Study Notes",
      },
      {
        sense: "Tactile / Atmospheric",
        quote: "Drows’d with the fume of poppies... last oozings hours by hours",
        note: "Heavy, dreamy fragrance and hypnotic slowness of the final cider drips.",
        source: "ODE TO AUTUMN Study Notes & Worksheet PDF",
      },
    ],
    themes: ["Contentment with the Harvest", "Slowed Passing of Time"],
    literalVsInterpretation: {
      literalFacts: [
        "Farm laborers thresh grain in granaries, reap fields among poppies, glean leftover stalks, and press apples for cider.",
        "By the end of the stanza, only \"last oozings\" remain in the cider-press.",
      ],
      interpretations: [
        {
          claim: "Pausing labor shows satisfaction rather than laziness",
          note: "Autumn's unhurried stillness reflects quiet contentment with an already abundant harvest, gently slowing time down toward evening.",
          source: "Textbook Comprehension A3 & Study Notes Q&A",
        },
      ],
    },
    atmosphere: "Drowsy, unhurried, golden harvest poise.",
    connections:
      "Transitions from Stanza 1’s morning ripeness to afternoon harvest work and slow resting—ending with the \"last oozings\" that lead directly into Stanza 3's sunset.",
    takeaways: [
      "Keats personifies Autumn in four concrete roles: seated harvester, sleeping reaper, balanced gleaner, and patient cider-watcher.",
      "Time noticeably slows from energetic reaping to \"hours by hours\" beside the press.",
    ],
    suggestedQuestions: [
      "What are the four ways Autumn is personified in Stanza 2?",
      "What effect does the fume of poppies have on Autumn?",
      "Why does sitting on a granary floor suggest contentment?",
    ],
  },
  {
    number: 3,
    id: "stanza-3",
    heading: "Twilight and Autumn’s Music",
    rhymeScheme: "ABABCDECDDE",
    lineRange: "Lines 23–33",
    imagePath: "/images/ode-to-autumn/stanzas/stanza-3/scene.png",
    placeholderCaption:
      "Evening landscape under rosy barred sunset clouds where a winding stream passes willow trees, stubble fields, hillside lambs, a robin perched near hedgerows, and swallows gathering across the sky.",
    visualBriefSummary:
      "Warm sunset light tints barred clouds rosy-gold over a winding brook lined with weeping willows, harvested stubble plains, distant lambs on hills, a singing robin, and migrating swallows.",
    introduction:
      "In the final stanza, Keats shifts from visual abundance to twilight acoustics—reassuring Autumn not to miss spring, because evening fields and skies possess their own rich chorus.",
    paraphrase:
      "Where are spring’s songs? Do not dwell on them, for Autumn has music of its own—as striped sunset clouds brighten the fading day and paint harvested stubble fields pink. In a mournful choir, small gnats hum above riverside willows, rising or sinking with the breeze; full-grown lambs bleat loudly from the hilly pasture; hedge-crickets sing; the red-breast robin whistles softly from an enclosed garden; and flocks of swallows twitter in the twilight sky.",
    lines: [
      {
        lineNumber: 23,
        text: "Where are the songs of spring? Ay, Where are they?",
        explanation:
          "Opens wistfully by noticing that spring’s birdsong has passed as nature moves toward late autumn.",
        source: "ODE TO AUTUMN Study Notes & Q&A",
      },
      {
        lineNumber: 24,
        text: "Think not of them, thou hast thy music too,—",
        explanation:
          "Consoles Autumn directly: do not mourn spring, because autumn possesses its own distinct music.",
        source: "ODE TO AUTUMN Study Notes & Textbook Q&A",
      },
      {
        lineNumber: 25,
        text: "While barred clouds bloom the soft-dying day,",
        explanation:
          "Streaked, horizontal sunset clouds catch warm glow and make the fading evening sky blossom with light.",
        source: "ODE TO AUTUMN Study Notes Q&A & Worksheet PDF",
      },
      {
        lineNumber: 26,
        text: "And touch the stubble-plains with rosy hue;",
        explanation:
          "The setting sun casts a pink-gold glow across bare harvested fields still dotted with cut grain stalks.",
        source: "ODE TO AUTUMN Study Notes Q&A",
      },
      {
        lineNumber: 27,
        text: "Then in a wailful choir the small gnats mourn",
        explanation:
          "Tiny winged gnats hum together in a sorrowful evening chorus beside the water.",
        source: "ODE TO AUTUMN Study Notes & Textbook Glossary",
      },
      {
        lineNumber: 28,
        text: "Among the river sallows, borne aloft",
        explanation:
          "The insects hover among riverside willow trees, lifted high when the breeze strengthens.",
        source: "ODE TO AUTUMN Study Notes & Textbook Glossary",
      },
      {
        lineNumber: 29,
        text: "Or sinking as the light wind lives or dies;",
        explanation:
          "Their rise and fall matches the gentle breathing of the fading evening breeze.",
        source: "ODE TO AUTUMN Study Notes",
      },
      {
        lineNumber: 30,
        text: "And full-grown lambs loud bleat from hilly bourn;",
        explanation:
          "Spring’s lambs, now grown large by autumn, call out clearly from the hilly stream valley or boundary.",
        source: "ODE TO AUTUMN Study Notes & Textbook Glossary",
      },
      {
        lineNumber: 31,
        text: "Hedge-crickets sing; and now with treble soft",
        explanation:
          "Crickets chirp steadily from the hedgerows while a gentle high-pitched melody begins nearby.",
        source: "ODE TO AUTUMN Study Notes",
      },
      {
        lineNumber: 32,
        text: "The red-breast whistles from a garden-croft;",
        explanation:
          "A robin sings its clear, soft whistle from a small enclosed cottage garden.",
        source: "ODE TO AUTUMN Study Notes & Textbook Glossary",
      },
      {
        lineNumber: 33,
        text: "And gathering swallows twitter in the skies.",
        explanation:
          "Closes as swallows flock together, chattering overhead before migrating away ahead of winter.",
        source: "ODE TO AUTUMN Study Notes Q&A",
      },
    ],
    vocabulary: [
      {
        term: "wailful",
        definition: "Sorrowful, mournful in sound.",
        source: "Textbook Glossary",
      },
      {
        term: "gnats",
        definition: "Small, biting or swarming flying insects.",
        source: "Textbook Glossary",
      },
      {
        term: "sallows",
        definition: "Willow trees growing near rivers.",
        source: "ODE TO AUTUMN Study Notes",
      },
      {
        term: "borne aloft",
        definition: "Carried high up in the air by the breeze.",
        source: "Textbook Glossary",
      },
      {
        term: "bourn",
        definition: "A boundary, valley, or small stream region.",
        source: "ODE TO AUTUMN Study Notes & Textbook Glossary",
      },
      {
        term: "garden-croft",
        definition: "A small enclosed plot used as a cottage or kitchen garden.",
        source: "ODE TO AUTUMN Study Notes & Textbook Glossary",
      },
    ],
    literaryDevices: [
      {
        name: "Auditory Imagery",
        evidence: "wailful choir of gnats, lambs bleating, hedge-crickets singing, red-breast whistling, swallows twittering",
        effect:
          "Builds a layered evening symphony proving autumn’s quiet music rivals spring’s.",
        source: "ODE TO AUTUMN Study Notes Q&A & Worksheet PDF",
      },
      {
        name: "Visual Imagery & Color",
        evidence: "“barred clouds bloom the soft-dying day, / And touch the stubble-plains with rosy hue”",
        effect:
          "Softens the bare post-harvest fields with warm pink-gold twilight rather than harsh barrenness.",
        source: "ODE TO AUTUMN Study Notes Q&A",
      },
      {
        name: "Apostrophe & Contrast",
        evidence: "“Where are the songs of spring? ... Think not of them, thou hast thy music too,—”",
        effect:
          "Addresses Autumn directly to accept transience with calm contemplation rather than regret.",
        source: "ODE TO AUTUMN Study Notes Q&A & Textbook Comprehension",
      },
    ],
    imagery: [
      {
        sense: "Auditory",
        quote: "small gnats mourn... lambs loud bleat... Hedge-crickets sing... red-breast whistles... swallows twitter",
        note: "Five creatures weave together low hums, clear bleats, chirps, soft whistles, and high sky-chatter.",
        source: "ODE TO AUTUMN Study Notes & Worksheet Q8",
      },
      {
        sense: "Visual",
        quote: "barred clouds bloom the soft-dying day, / And touch the stubble-plains with rosy hue",
        note: "Rosy sunset glow reflected over striped clouds and harvested wheat stubble.",
        source: "ODE TO AUTUMN Study Notes Q&A",
      },
    ],
    themes: ["Beauty in Transience", "Autumn’s Twilight Symphony"],
    literalVsInterpretation: {
      literalFacts: [
        "At sunset, gnats, grown lambs, hedge-crickets, a robin, and flocking swallows all make distinct evening sounds.",
        "Harvested stubble fields glow pink beneath striped clouds as swallows gather to migrate.",
      ],
      interpretations: [
        {
          claim: "Melancholic undertone of approaching winter",
          note: "Words like \"soft-dying day\", \"wailful choir\", \"mourn\", and \"gathering swallows\" gently signal that abundance is about to give way to winter’s scarcity—accepted with appreciative calm.",
          source: "ODE TO AUTUMN Study Notes Q&A & Textbook A4",
        },
      ],
    },
    atmosphere: "Contemplative, rosy twilight, gently bittersweet acoustics.",
    connections:
      "Completes the poem’s daily and seasonal arc—moving from Stanza 1’s morning mist and Stanza 2’s midday harvest to sunset and impending winter migration.",
    takeaways: [
      "Autumn does not imitate spring; it has its own evening chorus of five distinct creatures.",
      "\"Full-grown lambs\" and \"gathering swallows\" mark the passage of time honestly yet peacefully.",
    ],
    suggestedQuestions: [
      "What five creatures create Autumn's music in Stanza 3?",
      "Why does Autumn's music carry a slightly melancholic undertone?",
      "How do the clouds and stubble-plains look during the soft-dying day?",
    ],
  },
];
