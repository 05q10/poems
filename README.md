# Poems — Interactive Literary Experiences

A standalone, deployable Next.js (App Router + TypeScript + Tailwind CSS) poetry collection app at `D:\family\Ria\poems\`, currently featuring Robert Frost's *Stopping by Woods on a Snowy Evening* (`/stopping-by-woods`), with reusable stanza progression, study notes, Spark 3D Atlas rendering, and the **Ask the Poem** tutor powered by the Gemini REST API.

---

## Project Structure

```text
poems/
├── app/
│   ├── api/chat/route.ts               # Server-side Gemini API proxy (supports poemSlug)
│   ├── stopping-by-woods/
│   │   └── page.tsx                    # Route: /stopping-by-woods
│   ├── globals.css                     # Typography, snow & slow drift animations
│   ├── layout.tsx
│   └── page.tsx                        # Anthology library home: /
├── components/
│   ├── PoemExperience.tsx              # Main coordinator & keyboard navigation
│   ├── SnowyStage.tsx                  # Full-bleed stanza artwork + fallback placeholder
│   ├── StanzaNavigation.tsx            # Prev/Next, direct stanza jump, progress bar, Poets back-link
│   ├── StanzaReader.tsx                # Active stanza verses + inline line explanations
│   ├── StudyDrawer.tsx                 # Collapsible study notes (Devices, Literal vs Symbolic, Takeaways)
│   └── PoetryTutorChat.tsx             # Floating "Ask the Poem" chatbot UI
├── content/
│   ├── types.ts                        # Shared TypeScript interfaces for poems
│   ├── registry.ts                     # Central list of all poems in the collection
│   └── stopping-by-woods/
│       ├── poem-data.ts                # Structured literary data & stanza image paths
│       └── tutor-context.ts            # Grounded system instructions for Gemini
└── public/images/
    └── stopping-by-woods/
        └── stanzas/
            ├── stanza-1/scene.png
            ├── stanza-2/scene.png
            ├── stanza-3/scene.png
            └── stanza-4/scene.png
```

---

## 1. Local Installation & Development

```bash
cd poems
npm install
npm run dev
```

Open:
- Anthology home: [http://localhost:3000](http://localhost:3000)
- *Stopping by Woods on a Snowy Evening*: [http://localhost:3000/stopping-by-woods](http://localhost:3000/stopping-by-woods)

Production verification:

```bash
npm run lint
npx tsc --noEmit
npm run build
npm run start
```

---

## 2. Adding Stanza Images (*Stopping by Woods*)

The application renders an atmospheric winter placeholder if any image is absent. Place your four artwork files at:

- `public/images/stopping-by-woods/stanzas/stanza-1/scene.png`
- `public/images/stopping-by-woods/stanzas/stanza-2/scene.png`
- `public/images/stopping-by-woods/stanzas/stanza-3/scene.png`
- `public/images/stopping-by-woods/stanzas/stanza-4/scene.png`

See each `README.md` inside `public/images/stopping-by-woods/stanzas/stanza-1..4/` for continuity details.

---

## 3. Adding Another Poem Later

To add a new poem inside `poems/`:
1. Create a content folder `content/<poem-slug>/` with `poem-data.ts` and `tutor-context.ts`.
2. Create an image folder `public/images/<poem-slug>/stanzas/stanza-1..N/scene.png`.
3. Register the poem in `content/registry.ts`.
4. Add a route `app/<poem-slug>/page.tsx` rendering `<PoemExperience />`.

---

## 4. Gemini API Key (`Ask the Poem`)

Open `.env.local` inside `poems/` and paste your Gemini API key:

```env
GEMINI_API_KEY=your_gemini_api_key_here
GEMINI_MODEL=gemini-4-hydrogen
```

- `.env.local` is ignored by Git (`.gitignore` excludes `.env*` while keeping `.env.local.example`).
- If `GEMINI_MODEL` is empty, `/api/chat` defaults to `gemini-4-hydrogen`.
- If `GEMINI_API_KEY` is missing, the reading experience continues working normally and **Ask the Poem** shows a clean configuration prompt.

---

## 5. Deploying to Vercel

1. Push `poems/` (or set the Vercel **Root Directory** to `poems`).
2. Framework Preset: **Next.js**.
3. Add Vercel Environment Variables:
   - `GEMINI_API_KEY` (**required** for **Ask the Poem**)
   - `GEMINI_MODEL` (optional, defaults to `gemini-4-hydrogen`)
4. Deploy. Never commit `.env.local`.
