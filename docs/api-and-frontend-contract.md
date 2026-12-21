# API Contract, Frontend Alignment & Integration Notes

> **Status**: Modules 1–5 backend routes implemented on `http://127.0.0.1:8001`. Existing Next.js frontend files and `/api/chat` remain untouched.

---

## 1. Planned FastAPI Endpoints (`backend/app/api/routes/`)

All routes except `/api/v1/health` require `Authorization: Bearer <supabase_jwt>`.

| Method & Path | Purpose | Key Request / Response |
|---|---|---|
| `GET /api/v1/health` | Liveness & dependency readiness check | `{ status, env, langsmith_enabled }` |
| `POST /api/v1/poems` | Create a new poem workspace for the authenticated user | Request: `{ title, author, slug? }` -> Response: `PoemRecord` |
| `GET /api/v1/poems` | List the authenticated user's poems | Response: `PoemSummary[]` |
| `GET /api/v1/poems/{poem_id}` | Return complete poem structure aligned with `PoemEntry` (`metadata` + `stanzas[]`) | Response: `PoemDetailResponse` |
| `POST /api/v1/poems/{poem_id}/documents` | Upload PDF, DOCX, or TXT; retain file in private Supabase Storage; parse & index passages | Multipart file upload -> `{ document_id, filename, storage_path, parse_status, passage_count }` |
| `GET /api/v1/poems/{poem_id}/documents` | List uploaded source documents for the poem | Response: `SourceDocument[]` |
| `GET /api/v1/poems/{poem_id}/documents/{document_id}/download` | Generate short-lived signed URL for the retained private file | Response: `{ signed_url, expires_in }` |
| `POST /api/v1/poems/{poem_id}/analyze` | Queue asynchronous LangGraph literary analysis run (`202 Accepted`) | Request: `{ poem_text?, stanzas?, max_revisions?, max_concurrency? }` -> `AnalyzeStartResponse` |
| `GET /api/v1/poems/{poem_id}/analysis/status` | Poll active/latest analysis workflow and verification summary | Response: `AnalysisStatusResponse` |
| `GET /api/v1/poems/{poem_id}/analysis` | Retrieve published, verified poem entry matching `PoemEntry` | Response: `PoemEntryResponse` |
| `POST /api/v1/poems/{poem_id}/analysis/runs/{run_id}/resume` | Resume failed/interrupted run from `langgraph` checkpoint (`202 Accepted`) | Response: `AnalyzeStartResponse` |
| `POST /api/v1/chat` | Send a grounded tutor question using LangGraph checkpointed state | Request matches existing `/api/chat` (`{ poemSlug, stanza, messages, threadId? }`) -> Response: `{ reply, model, threadId, citations[] }` |
| `GET /api/v1/chat/{thread_id}/history` | Retrieve persisted conversation turns & citations for a user-owned thread | Response: `{ threadId, messages[] }` |

---

## 2. Structured Output Mapping to `content/types.ts`

To guarantee seamless future integration with `PoemExperience.tsx`, `StanzaReader.tsx`, and `StudyDrawer.tsx`, the backend Pydantic schemas in `backend/app/schemas/poem.py` map 1:1 to `content/types.ts`:

- `PoemMetadata`:
  - `title`, `author`, `writtenYear`, `writtenLocation`, `publishedFirst`, `collection`, `form`, `meter`, `rhymePattern`, `canonicalSource`, `textualVariants[]`, `artisticContinuityNote`
- `StanzaData`:
  - `number`, `id`, `heading`, `rhymeScheme`, `lineRange`, `imagePath`, `placeholderCaption`, `visualBriefSummary`, `introduction`, `paraphrase`, `lines[]`, `vocabulary[]`, `literaryDevices[]`, `imagery[]`, `themes[]`, `literalVsInterpretation`, `atmosphere`, `connections`, `takeaways[]`, `suggestedQuestions[]`

### Traceability Extension (Additive & Backward-Compatible)
Every explanation-bearing item in `content/types.ts` already includes `source: string`:
- `LineExplanation.source`
- `VocabularyItem.source`
- `LiteraryDevice.source`
- `SensoryDetail.source`
- `LiteralVsInterpretation.interpretations[i].source`

The backend will:
1. Populate `source` with a concise, deterministic reference string (e.g., `"Theme & Analysis.docx (¶12)"`, `"Worksheet.pdf (p. 2, ¶4)"`, or `"Not covered in uploaded sources"`), preserving full compatibility with existing TypeScript components.
2. Attach additive traceability fields (`evidenceStatus` and `citations?: SourceCitation[]`, plus structured thematic entries alongside `themes: string[]`) that existing UI ignores safely until opted in:
   - `evidenceStatus`: `"directly_supported" | "inferred_from_sources" | "not_covered"`
   - `citations[]`:
     - `documentId`: UUID of `source_documents`
     - `filename`: Original uploaded filename
     - `storagePath`: Private Supabase Storage path
     - `pageNumber`: 1-indexed page number (`null` for DOCX/TXT)
     - `paragraphIndex`: 1-indexed paragraph number
     - `charStart` / `charEnd`: Character span within the page/document
     - `passageId`: UUID of `document_passages`
     - `passageText`: Exact supporting passage text
     - `quotedExcerpt`: Exact substring supporting the claim

---

## 3. Identified Integration Conflicts & Mitigations

1. **Duplicate Interface Definitions & Literal Union Narrowing (`content/stopping-by-woods/poem-data.ts` vs `content/types.ts`)**
   - *Observation*: `content/types.ts` defines `StanzaData.number: number`, while `content/stopping-by-woods/poem-data.ts` re-declares `StanzaData` locally with `number: 1 | 2 | 3 | 4`.
   - *Impact*: Arbitrary poems with more or fewer than 4 stanzas cannot satisfy `1 | 2 | 3 | 4`.
   - *Mitigation*: Backend schemas must target `content/types.ts` (`number: int`, `>= 1`). Later frontend integration should import types exclusively from `content/types.ts`.

2. **Non-Serializable Function on `PoemEntry` (`content/registry.ts`)**
   - *Observation*: `PoemEntry` requires `buildTutorSystemInstruction: (currentStanzaNumber: number) => string`.
   - *Impact*: JSON API responses from FastAPI cannot serialize a TypeScript function.
   - *Mitigation*: Keep `PoemExperienceProps` (`poemSlug`, `metadata`, `stanzas`, `manifestUrl`) decoupled from `PoemEntry.buildTutorSystemInstruction` (which it already is!). Prompt assembly moves into the LangGraph tutor node on the backend.

3. **Python Environment & `requirements.txt` Collision**
   - *Observation*: Root `requirements.txt` (`numpy==2.4.6`, `pillow==13.0.0`, `scipy==1.17.1`, `OpenEXR==3.5.5`) and `.venv` (Python 3.11.9) support the existing 3D RGB-D `.splatbin` asset pipeline.
   - *Mitigation*: Keep root `requirements.txt` untouched and manage FastAPI/LangGraph/Supabase dependencies in `backend/requirements.txt` (with its own isolated virtual environment inside `backend/.venv` or a separate env).

4. **`app/api/chat/route.ts` Model Default vs `README.md` & Stateful Checkpointing**
   - *Observation*: `app/api/chat/route.ts` defaults to `gemini-2.5-flash` (while `README.md` documents `gemini-4-hydrogen`), slices `messages` to the last 10–12 turns statelessly, and returns `{ reply, model }`.
   - *Mitigation*: FastAPI `/api/v1/chat` accepts the same `{ poemSlug, stanza, messages }` shape (plus optional `threadId` / `poemId`), preserves `{ reply, model }` in its response while adding `threadId` and `citations`, and reads `GEMINI_MODEL` from backend config.

5. **`StudyDrawer.tsx` Does Not Currently Render `source` Metadata**
   - *Observation*: `StudyDrawer.tsx` displays `explanation`, `definition`, `effect`, `note`, etc., without rendering the `.source` property already present in `content/types.ts`.
   - *Mitigation*: No conflict for current functionality; future frontend integration can render `.source` badges and clickable passage drawers from `citations[]` without altering existing data contracts.

6. **Poem-Specific Visual Fallback (`SnowyStage.tsx` & `SparkPoemStage.tsx`)**
   - *Observation*: `SnowyStage.tsx` hardcodes winter pine/lake SVG fallbacks and `SNOWFLAKES`, and `SparkPoemStage.tsx` renders `WinterSnowMotes`.
   - *Mitigation*: Keep `manifestUrl` optional (`SnowyStage` activates when `manifestUrl` is omitted). Future multi-poem visual themes should parameterize or swap stage components cleanly without modifying Frost's stage.

7. **TypeScript `tsconfig.json` `include` Glob**
   - *Observation*: `tsconfig.json` includes `["**/*.ts", "**/*.tsx", ...]` and excludes only `node_modules`.
   - *Mitigation*: Ensure `backend/` contains only Python/config files (no `.ts` files) so `npx tsc --noEmit` and Next.js builds remain completely unaffected.
