# System Architecture: Poems Extension Backend

## 1. Overview & Guiding Constraints

The existing **Poems** application is a Next.js (App Router, TypeScript, Tailwind CSS) interactive literary reading and 3D/2D visualization app centered on Robert Frost's *Stopping by Woods on a Snowy Evening*.

This extension introduces a separate Python backend (`backend/`) powered by **FastAPI**, **LangChain**, **LangGraph**, **Google Gemini**, **LangSmith**, and **Supabase** (Auth, PostgreSQL, and Storage), without altering any existing frontend routes, components, TypeScript interfaces, or the root 3D asset-processing `requirements.txt`.

### Non-Negotiable Preservation Rules
- Existing frontend routes (`/`, `/stopping-by-woods`, `/api/chat`) and components (`PoemExperience`, `StanzaReader`, `StudyDrawer`, `SparkPoemStage`, `SnowyStage`, `StanzaNavigation`, `PoetryTutorChat`) remain intact and functional.
- Root `requirements.txt` (`numpy`, `pillow`, `scipy`, `OpenEXR`) and `.venv` remain dedicated to the 3D RGB-D `.splatbin` / image pipeline.
- Backend Python dependencies live solely in `backend/requirements.txt`.

---

## 2. High-Level Component Architecture

```text
+-----------------------------------------------------------------------+
| Next.js Frontend (Existing - Preserved)                               |
|  - Anthology Home (/) & Poem Reader (/stopping-by-woods)              |
|  - PoemExperience -> SparkPoemStage / SnowyStage + StanzaReader       |
|  - StudyDrawer + PoetryTutorChat -> /api/chat                         |
+-----------------------------------+-----------------------------------+
                                    | (Future Phase: JWT + REST/SSE)
                                    v
+-----------------------------------------------------------------------+
| FastAPI Backend (backend/)                                            |
|  - Auth Middleware: Supabase JWT verification (core/security.py)      |
|  - API Routers: /health, /documents, /poems, /chat                    |
|  - Observability: LangSmith tracing (core/observability.py)           |
+---------+-----------------------------------+-------------------------+
          |                                   |
          v                                   v
+-------------------------------+   +-----------------------------------+
| LangGraph Orchestration       |   | Supabase Platform                 |
|  - Ingestion & Chunking Node  |   |  - Supabase Auth (multi-user JWT) |
|  - Stanza Analysis Node       |   |  - Private Storage Bucket         |
|  - Citation Verifier Node     |   |    (PDF, DOCX, TXT retention)     |
|  - Grounded Tutor Node        |   |  - PostgreSQL + RLS (user-scoped) |
|  - Gemini LLM via LangChain   |   |  - Optional pgvector (future RAG) |
|  - Checkpoints (`langgraph`)  |   |  - Separate Final Analysis Tables |
+-------------------------------+   +-----------------------------------+
```

---

## 3. Relationship to Existing Frontend Components

| Existing Frontend File | Current Role | Planned Backend Relationship |
|---|---|---|
| `content/types.ts` | Canonical TypeScript interfaces (`PoemMetadata`, `StanzaData`, `LineExplanation`, `VocabularyItem`, `LiteraryDevice`, `SensoryDetail`, `LiteralVsInterpretation`, `PoemEntry`). | Backend Pydantic models (`backend/app/schemas/poem.py`) mirror these exact field names and types so serialized poem payloads can hydrate `PoemExperience`, `StanzaReader`, and `StudyDrawer` directly. |
| `content/registry.ts` | Static registry (`POEMS`) mapping slugs to metadata, stanzas, `manifestUrl`, and `buildTutorSystemInstruction()`. | Continues serving built-in curated poems. Dynamic user-uploaded poems will be fetched from `GET /api/v1/poems/{poem_id}` and adapted into the `PoemExperienceProps` shape. |
| `components/PoemExperience.tsx` | Coordinates active stanza index, line selection, `StudyDrawer`, `SparkPoemStage`/`SnowyStage`, and `PoetryTutorChat`. | Accepts `poemSlug`, `metadata`, `stanzas`, and optional `manifestUrl`. Can consume backend-generated `metadata` and `stanzas` without changing its internal state machine. |
| `components/StanzaReader.tsx` | Displays verse lines, clickable line explanations, paraphrase summary, and atmosphere. | Consumes `StanzaData.lines`, `paraphrase`, `atmosphere`, `rhymeScheme`. |
| `components/StudyDrawer.tsx` | Four-tab drawer (*Lines & Words*, *Devices & Senses*, *Literal vs. Symbolic*, *Key Points*). | Consumes `PoemMetadata` and `StanzaData`. Currently ignores the `source` string on sub-items; backend will populate both a readable `source` string and structured `citations[]` for future UI display. |
| `components/SparkPoemStage.tsx` & `SnowyStage.tsx` | Renders 3D `.splatbin` Atlas scenes or 2D `scene.png` / SVG fallback. | `manifestUrl` remains optional. New poems can default to `SnowyStage` placeholder/2D artwork until image or 3D generation is explicitly added later. |
| `components/PoetryTutorChat.tsx` & `app/api/chat/route.ts` | Floating chat UI posting `{ poemSlug, stanza, messages }` to `/api/chat` and calling Gemini REST API with `buildTutorSystemInstruction`. | In a future integration phase, `/api/chat` (or a backend-aware client) routes requests to FastAPI `/api/v1/chat`, replacing static prompt construction with a checkpointed LangGraph tutor agent grounded in the user's Supabase-stored source chunks. |

---

## 4. Multi-User Authentication & Private Storage Flow

1. **Authentication**: Users sign in via Supabase Auth (JWT). Next.js or direct client calls pass `Authorization: Bearer <access_token>` to FastAPI.
2. **JWT Verification**: `backend/app/core/security.py` validates the Supabase JWT signature/audience/expiry and extracts `user_id` (`sub` claim).
3. **Private Storage Retention**:
   - Uploaded `.pdf`, `.docx`, and `.txt` study materials are stored in a **private** Supabase Storage bucket (`poem-sources`).
   - Object path convention: `{user_id}/{poem_id}/{document_id}/{sanitized_filename}`.
   - Bucket policies restrict `SELECT`, `INSERT`, `UPDATE`, and `DELETE` to `auth.uid() = owner` (or matching leading path folder `{user_id}`).
   - Backend accesses storage either with the user's scoped JWT or via service role strictly after validating ownership against `documents.user_id`.
4. **Database Isolation (RLS) & User-Scoped Repositories**: Every user-owned table (`poems`, `source_documents`, `document_passages`, `poem_stanzas`, `literary_citations`, `chat_threads`) enforces PostgreSQL Row Level Security (`user_id = auth.uid()`). Additionally, all backend persistence runs through **user-scoped database repositories** (`backend/app/db/repositories.py`) that require `user_id` on every query and mutation to enforce authenticated ownership at the application layer as well as the DB layer.

---

## 5. Source Traceability & Grounding Design

Every literary explanation, vocabulary entry, literary device note, symbolism/interpretation claim, thematic interpretation, and tutor chat reply **must** be traceable back to stored source materials and carry an explicit **evidence classification**:

### Evidence Classifications
Every claim or structured literary entry is classified into one of three values:
- `directly_supported` — Explicitly stated in the uploaded source text or poem text, backed by exact quoted passage(s), filename, and page/paragraph reference.
- `inferred_from_sources` — A reasoned literary inference synthesized from one or more cited passages (e.g., connecting imagery or tone across passages), clearly separated from literal/explicit text and still citing the supporting passage(s).
- `not_covered` — The uploaded documents and poem text do not contain evidence for the question/field; the system must state this explicitly rather than fabricating details, with empty or null citation references as appropriate.

### Deterministic Ingestion Pipeline (Embeddings Optional / Deferred)
1. **Deterministic Extraction (`services/document_parser.py`)**:
   - **PDF**: Extract text per page (`page_number`, 1-indexed) and split into ordered paragraphs/chunks with character offsets (`char_start`, `char_end`).
   - **DOCX**: Extract paragraphs in document order (`paragraph_index`, 1-indexed; optional section/heading path) and character offsets.
   - **TXT**: Split by blank-line paragraphs (`paragraph_index`, 1-indexed) and line/character offsets (`line_start`, `line_end`, `char_start`, `char_end`).
2. **Immutable Passage Storage (No Forced Embeddings)**:
   - Each parsed unit is stored deterministically in `document_passages` with `document_id`, `filename`, `page_number` (for PDF), `paragraph_index`, and `passage_text`.
   - Initial retrieval uses deterministic full-text / keyword / structural filtering (by `poem_id`, `stanza_number`, filename, and lexical/FTS match). Vector embeddings (`services/embeddings.py`, `pgvector`) are kept strictly as an **optional future retrieval enhancement** and are NOT required for initial ingestion.
3. **LangGraph Citation Verification Node (`graph/nodes/citation_verifier.py`)**:
   - Before persisting generated `StanzaData` or returning a tutor answer, the verifier validates each item's `evidence_status` (`directly_supported`, `inferred_from_sources`, or `not_covered`), confirms every `passage_id` belongs to `(user_id, poem_id)`, and checks that `quoted_excerpt` matches the stored `passage_text`.
   - Each structured item carries both:
     - `source`: human-readable string matching `content/types.ts` (e.g., `"Theme & Analysis.docx · ¶14"` or `"Worksheet.pdf · p. 2, ¶3"` or `"Not covered in uploaded sources"`).
     - `evidenceStatus` & `citations`: structured fields containing `evidence_status` and `SourceCitation[]` (`document_id`, `filename`, `storage_path`, `page_number`, `paragraph_index`, `passage_id`, `exact_passage`, `quoted_excerpt`).

---

## 6. LangGraph Checkpointing, Final Saved Analysis Separation & LangSmith Tracing

### Separation of Checkpoints from Final Saved Poem Analysis
- **Execution Checkpoints (`langgraph` schema)**: `langgraph-checkpoint-postgres` (`AsyncPostgresSaver`) stores intermediate graph state, retryable workflow steps, and conversational tutor turns in a dedicated PostgreSQL schema (`langgraph`). Checkpoints are ephemeral/execution-state records.
- **Final Saved Poem Analysis (`public` schema)**: Verified, publication-ready literary structures (`poems`, `poem_stanzas`, `literary_citations`) live in separate `public` domain tables. Only after the LangGraph `citation_verifier` node passes does the application commit the final structured analysis to `poem_stanzas` and `literary_citations`. Deleting or resetting a LangGraph checkpoint thread never corrupts saved poem analyses, and re-running analysis overwrites/versions the saved analysis cleanly.
- **Thread Scoping & Ownership Guard**:
  - Analysis pipelines use deterministic thread IDs such as `analysis:{user_id}:{poem_id}`.
  - Tutor chat sessions use `chat:{user_id}:{poem_id}:{session_id}`.
  - FastAPI + user-scoped repositories verify `(user_id, poem_id)` ownership before reading or resuming any LangGraph `thread_id`, preventing cross-user checkpoint access.

### LangSmith Tracing
- Configured centrally in `backend/app/core/observability.py` via environment variables (`LANGSMITH_TRACING=true`, `LANGSMITH_API_KEY`, `LANGSMITH_PROJECT`, `LANGSMITH_ENDPOINT`).
- Every LangGraph execution and Gemini call attaches metadata tags (`user_id`, `poem_id`, `stanza_number`, `workflow_type`, `model_name`) while omitting raw document binaries or secrets from trace metadata.
