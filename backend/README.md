# Poems Literary Backend (`backend/`)

FastAPI + Supabase + LangGraph literary analysis backend extending the Next.js **Poems** application without modifying existing frontend components or the root 3D asset-processing `requirements.txt`.

---

## 1. Dependencies

Install isolated backend dependencies into `backend/.venv` from `backend/requirements.txt` (do **not** overwrite the root `requirements.txt` or `.venv`):

- `fastapi`, `uvicorn[standard]`, `pydantic`, `python-dotenv`, `python-multipart`
- `httpx` (async Supabase Auth, PostgREST, and private Storage HTTP client)
- `pymupdf` (deterministic PDF text extraction)
- `langgraph`, `langchain-core`, `langchain-google-genai`, `langsmith`, `langgraph-checkpoint-postgres`, `psycopg[binary]`, `psycopg-pool`
- `psycopg2-binary`, `pytest`, `pytest-asyncio` (testing & local PostgreSQL migration validation)

*(DOCX and TXT extraction use Python's standard library `zipfile`, `xml.etree.ElementTree`, and UTF-8 decoding with zip-bomb and DOCTYPE/ENTITY protections.)*

---

## 2. Environment Variables

Copy `backend/.env.example` to `backend/.env` or `backend/.env.local` (`.env.local` overrides `.env`; process environment variables override both) and configure:

| Variable | Required | Default | Purpose |
|---|---|---|---|
| `APP_NAME` | No | `Poems Literary Backend` | FastAPI application title |
| `APP_ENV` | No | `development` | `development` \| `staging` \| `production` \| `test` |
| `DEBUG` | No | `false` | FastAPI debug flag |
| `API_HOST` | No | `127.0.0.1` | Development server bind host |
| `API_PORT` | No | `8001` | Single consistent development server port |
| `API_V1_PREFIX` | No | `/api/v1` | API route prefix |
| `CORS_ORIGINS` | No | `http://localhost:3000,http://127.0.0.1:3000` | Allowed frontend origins |
| `SUPABASE_URL` | For Auth/DB/Storage | — | Supabase project URL |
| `SUPABASE_ANON_KEY` | For Auth/User ops | — | Public anon key used with caller JWTs (RLS enforced) |
| `SUPABASE_SERVICE_ROLE_KEY` | Admin ops only | — | Strictly server-side administrative key |
| `SUPABASE_STORAGE_BUCKET` | For Uploads | `poem-sources` | Private Supabase Storage bucket name |
| `SUPABASE_TIMEOUT_SECONDS` | No | `10.0` | HTTP timeout for Supabase requests |
| `MAX_UPLOAD_SIZE_BYTES` | No | `10485760` (10 MiB) | Maximum upload size per document |
| `MAX_DOCX_UNCOMPRESSED_BYTES` | No | `52428800` (50 MiB) | Uncompressed `word/document.xml` safety limit |
| `DOCUMENT_RECOVERY_STALE_SECONDS` | No | `300` (5 min) | Age before `pending`/`parsing` documents become eligible for recovery |
| `DOCUMENT_RECOVERY_BATCH_LIMIT` | No | `50` | Max documents processed per recovery batch |
| `SUPABASE_DB_URL` | For Checkpointing | — | PostgreSQL connection URI (`psycopg`) used exclusively by LangGraph `AsyncSafePostgresSaver` targeting `search_path=langgraph,public` |
| `GEMINI_API_KEY` | For Analysis | — | Google Gemini API key (`ChatGoogleGenerativeAI`) |
| `GEMINI_MODEL` | For Analysis | `gemini-3.5-flash-lite` | Default Gemini model |
| `ANALYSIS_MAX_REVISIONS` | No | `2` | Maximum bounded conditional-revision cycles after citation verification failure |
| `ANALYSIS_MAX_CONCURRENCY` | No | `4` | Maximum parallel LangGraph `Send` stanza workers (`RunnableConfig.max_concurrency`) |
| `ANALYSIS_PASSAGES_PER_STANZA` | No | `8` | Top relevant passages selected per stanza |
| `ANALYSIS_LLM_TIMEOUT_SECONDS` | No | `60.0` | Timeout per Gemini stanza call |
| `ANALYSIS_LLM_MAX_RETRIES` | No | `2` | Bounded retries for Gemini transient/rate-limit errors |
| `LANGSMITH_TRACING` | Optional | `false` | Enable LangSmith tracing (`LANGCHAIN_TRACING_V2` also supported) |
| `LANGSMITH_API_KEY` | Optional | — | LangSmith API key (`LANGCHAIN_API_KEY` also supported) |
| `LANGSMITH_PROJECT` | Optional | `poems-literary-backend` | LangSmith project name (`LANGCHAIN_PROJECT` also supported) |

---

## 3. Supported Document Formats & Limits

- **PDF** (`.pdf`, `application/pdf` / `application/x-pdf`): Extracts text per 1-indexed `page_number` and 1-indexed `paragraph_index` with character offsets. Image-only / scanned PDFs without extractable text are detected and rejected with `422` (`SCANNED_PDF_REQUIRES_OCR`); OCR is reserved for a future feature.
- **DOCX** (`.docx`, `application/vnd.openxmlformats-officedocument.wordprocessingml.document`): Extracts paragraphs in document order (`page_number = null`, 1-indexed `paragraph_index`, `section_heading` from Word heading styles, character offsets).
- **TXT** (`.txt`, `text/plain`): Validates UTF-8 (BOM-safe, rejects binary NUL bytes) and extracts blank-line-separated paragraphs (`page_number = null`, 1-indexed `paragraph_index`, `line_start`, `line_end`, character offsets).
- **Size Limit**: Configurable via `MAX_UPLOAD_SIZE_BYTES` (default 10 MiB). Oversized uploads return `413`; empty files return `422`; extension/MIME mismatches return `415`.

---

## 4. Supabase Storage Bucket & Policy Migration

Migrations in `backend/migrations/` (run in order `0001` through `0005` on your Supabase project before manual testing):

1. `0001_initial_core_tables.sql` — Extensions, isolated `langgraph` schema, `poems`, `source_documents`, `document_passages`
2. `0002_analysis_versions_and_literary_tables.sql` — Versioning, workflows, stanzas, lines, annotations, typed `literary_citations`
3. `0003_visual_assets_and_chat.sql` — Visual bibles, scene plans, generated assets, chat threads/messages
4. `0004_rls_policies.sql` — User-scoped RLS across all 18 `public` tables
5. `0005_storage_poem_sources_policies.sql` — Ensures private `poem-sources` bucket (`public = false`, 10 MiB limit, allowed MIME types) and strict `storage.objects` RLS policies:
   - `SELECT`, `INSERT`, and `DELETE` restricted `TO authenticated` where `(storage.foldername(name))[1] = auth.uid()::text` and path contains at least 3 folder segments (`{user_id}/{poem_id}/{document_id}/{filename}`).
   - **No `UPDATE` policy** is created for `poem-sources`, blocking `x-upsert: true` overwrites and metadata tampering at the Storage RLS layer.
   - **No `anon` policies** are granted; anonymous access is denied.
   - Application uploads also set `x-upsert: false` and never expose public or signed download URLs.
6. `0006_atomic_analysis_commit_rpc.sql` — `SECURITY INVOKER` PostgreSQL RPC `public.commit_poem_analysis(uuid, uuid, jsonb, jsonb)` granting `EXECUTE` to `authenticated` for atomic single-transaction persistence of `poem_stanzas`, `poem_lines`, annotation child tables, typed `literary_citations`, `analysis_versions`, and `poems.active_analysis_version_id`.

The backend **never** silently creates or alters buckets at runtime; if the bucket does not exist, uploads fail cleanly with `503 Service Unavailable`.

---

## 5. Document Ingestion Recovery Service

`backend/app/services/document_recovery.py` (`DocumentRecoveryService`) provides a user-scoped recovery mechanism callable by a future scheduled job (without Celery or Redis):

- `recover_incomplete_documents(...)`: Queries `UserDocumentRepository.list_recoverable_documents(...)` for documents owned by the authenticated user in `failed` status or `pending`/`parsing` older than `DOCUMENT_RECOVERY_STALE_SECONDS`.
- `recover_document(document_id)`:
  - Skips documents already in `parse_status == 'parsed'` (never overwrites completed extractions).
  - Downloads the retained binary from private Storage via `SupabaseStorageService.download_bytes(...)` and verifies its SHA-256 checksum against `source_documents.sha256_checksum`.
  - Re-runs deterministic extraction (`extract_document_passages`), computes deterministic `uuid5` passage IDs, filters out already-stored IDs/locations, and inserts missing passages via `insert_passages_idempotent(...)` (`on_conflict=id`, `resolution=ignore-duplicates`).
  - Updates `source_documents` to `parse_status = 'parsed'` (clearing `parse_error`), or records meaningful failure details in `parse_error` with `parse_status = 'failed'`.

### Known Consistency Limitations
- Supabase Storage HTTP and PostgREST HTTP are separate services; **distributed cross-service ACID atomicity is NOT guaranteed**.
- Upload compensation deletes Storage objects if initial `source_documents` insertion fails, and `DocumentRecoveryService` ensures eventual convergence for `pending`/`failed` documents if passage insertion or final status update fails.

---

## 6. API Endpoints (`/api/v1`)

All document endpoints require `Authorization: Bearer <supabase_jwt>`.

| Method & Path | Description |
|---|---|
| `GET /api/v1/health` | Service liveness and boolean integration readiness flags |
| `POST /api/v1/poems/{poem_id}/documents` | Upload PDF/DOCX/TXT, validate & extract deterministically, retain original file in private Storage, and persist metadata + passages |
| `GET /api/v1/documents` | List source documents owned by the authenticated user (`?poem_id=&limit=&offset=`) |
| `GET /api/v1/poems/{poem_id}/documents` | List source documents for an owned poem (`?limit=&offset=`) |
| `GET /api/v1/documents/{document_id}` | Get document metadata and extraction status |
| `GET /api/v1/documents/{document_id}/passages` | Get ordered extracted passages with pagination (`?limit=&offset=`) |
| `DELETE /api/v1/documents/{document_id}` | Safely delete the Storage object first, then delete the database metadata and cascaded passages |
| `POST /api/v1/poems/{poem_id}/analyze` | Start non-blocking LangGraph literary analysis run (`202 Accepted`), creating `analysis_versions` & `workflow_runs` and dispatching parallel stanza analysis |
| `GET /api/v1/poems/{poem_id}/analysis/status` | Poll workflow and citation-verification status without exposing internal checkpoints |
| `GET /api/v1/poems/{poem_id}/analysis` | Retrieve published, verified poem analysis in `PoemEntryResponse` (`content/types.ts`) shape |
| `POST /api/v1/poems/{poem_id}/analysis/runs/{run_id}/resume` | Resume a failed or interrupted analysis workflow from its user-scoped `langgraph` checkpoint (`202 Accepted`) |

---

## 7. Automated Tests vs. Manual Testing Scope

- **Local Automated Tests (NO live Supabase or Gemini required)**:
  ```powershell
  backend\.venv\Scripts\python.exe -m pytest -c backend/pytest.ini backend/tests -v
  ```
  Runs unit, API (mocked Supabase HTTP/Storage), recovery, and live disposable PostgreSQL 18 migration/RLS/storage-policy tests without touching any live Supabase project.
- **Integration Tests Requiring a Configured Supabase Project**:
  Steps 1–15 below execute against a real Supabase project after you apply migrations `0001`–`0005` manually.
- **Development-Data-Only Tests**:
  Creating test poems via `backend/scripts/create_dev_poem.py` (blocked when `APP_ENV=production`) and uploading/deleting/cross-user testing must **only** be run against development test accounts and development data.

---

## 8. Manual End-to-End Testing Instructions (PowerShell)

> **Prerequisites (one-time on your development Supabase project)**:
> 1. Apply migrations `backend/migrations/0001_*.sql` through `0005_*.sql` in order via the Supabase SQL Editor or Supabase CLI.
> 2. Confirm the private `poem-sources` bucket (`public = false`) exists under **Storage**.
> 3. Ensure at least two development test users exist in **Authentication -> Users** (`User A` and `User B`).
> 4. Create `backend/.env` (or `backend/.env.local`) from `backend/.env.example` with `<YOUR_SUPABASE_URL>`, `<YOUR_SUPABASE_ANON_KEY>`, `API_HOST="127.0.0.1"`, `API_PORT=8001`, and `APP_ENV="development"`.

### Step 1: Start the FastAPI Backend
```powershell
Set-Location D:\family\Ria\poems\backend
python -m uvicorn app.main:app --host 127.0.0.1 --port 8001 --reload
```
Verify health in a second PowerShell terminal:
```powershell
curl.exe -s http://127.0.0.1:8001/api/v1/health
```

### Step 2: Authenticate and Obtain Valid Supabase Access Tokens
Replace `<YOUR_SUPABASE_URL>`, `<YOUR_SUPABASE_ANON_KEY>`, `<USER_A_EMAIL>`, `<USER_A_PASSWORD>`, `<USER_B_EMAIL>`, and `<USER_B_PASSWORD>`:
```powershell
$SUPABASE_URL = "<YOUR_SUPABASE_URL>"
$ANON_KEY = "<YOUR_SUPABASE_ANON_KEY>"

$authA = Invoke-RestMethod -Method Post `
  -Uri "$SUPABASE_URL/auth/v1/token?grant_type=password" `
  -Headers @{ apikey = $ANON_KEY; "Content-Type" = "application/json" } `
  -Body (@{ email = "<USER_A_EMAIL>"; password = "<USER_A_PASSWORD>" } | ConvertTo-Json)
$TOKEN_A = $authA.access_token

$authB = Invoke-RestMethod -Method Post `
  -Uri "$SUPABASE_URL/auth/v1/token?grant_type=password" `
  -Headers @{ apikey = $ANON_KEY; "Content-Type" = "application/json" } `
  -Body (@{ email = "<USER_B_EMAIL>"; password = "<USER_B_PASSWORD>" } | ConvertTo-Json)
$TOKEN_B = $authB.access_token
```

### Step 3: Create or Identify a Development Test Poem
Because `POST /api/v1/poems` is not yet exposed, use the development-only helper (refuses `APP_ENV=production`):
```powershell
Set-Location D:\family\Ria\poems
python backend/scripts/create_dev_poem.py --token $TOKEN_A --slug dev-test-poem
```
Copy the printed `poem_id` into `$POEM_ID`:
```powershell
$POEM_ID = "<PASTE_POEM_ID_FROM_OUTPUT>"
```

### Step 4: Upload a PDF
```powershell
curl.exe -s -X POST "http://127.0.0.1:8001/api/v1/poems/$POEM_ID/documents" `
  -H "Authorization: Bearer $TOKEN_A" `
  -F "file=@<PATH_TO_SAMPLE_PDF>;type=application/pdf"
```

### Step 5: Upload a DOCX
```powershell
curl.exe -s -X POST "http://127.0.0.1:8001/api/v1/poems/$POEM_ID/documents" `
  -H "Authorization: Bearer $TOKEN_A" `
  -F "file=@<PATH_TO_SAMPLE_DOCX>;type=application/vnd.openxmlformats-officedocument.wordprocessingml.document"
```

### Step 6: Upload a TXT
```powershell
curl.exe -s -X POST "http://127.0.0.1:8001/api/v1/poems/$POEM_ID/documents" `
  -H "Authorization: Bearer $TOKEN_A" `
  -F "file=@<PATH_TO_SAMPLE_TXT>;type=text/plain"
```

### Step 7: List Uploaded Documents
```powershell
curl.exe -s -H "Authorization: Bearer $TOKEN_A" "http://127.0.0.1:8001/api/v1/documents"
curl.exe -s -H "Authorization: Bearer $TOKEN_A" "http://127.0.0.1:8001/api/v1/poems/$POEM_ID/documents"
```
Save one `document.id` into `$DOC_ID`:
```powershell
$DOC_ID = "<PASTE_DOCUMENT_ID>"
```

### Step 8: Retrieve Document Metadata & Extraction Status
```powershell
curl.exe -s -H "Authorization: Bearer $TOKEN_A" "http://127.0.0.1:8001/api/v1/documents/$DOC_ID"
```

### Step 9 & Step 10: Retrieve Extracted Passages & Verify Offsets
```powershell
curl.exe -s -H "Authorization: Bearer $TOKEN_A" "http://127.0.0.1:8001/api/v1/documents/$DOC_ID/passages?limit=5&offset=0"
```
Inspect each returned item for:
- `filename`: matches original filename
- `page_number`: 1-indexed for PDF, `null` for DOCX/TXT
- `paragraph_index`: 1-indexed paragraph index
- `char_start` / `char_end`: `char_end >= char_start` (and `line_start`/`line_end` for TXT)
- `id`: deterministic UUIDv5 matching `(document_id, page_number, paragraph_index)`

### Step 11: Test Unsupported File Types (Expect `415`)
```powershell
"invalid" | Out-File -Encoding utf8 "$env:TEMP\bad.exe"
curl.exe -i -X POST "http://127.0.0.1:8001/api/v1/poems/$POEM_ID/documents" `
  -H "Authorization: Bearer $TOKEN_A" `
  -F "file=@$env:TEMP\bad.exe;type=application/octet-stream"
```

### Step 12: Test Oversized Uploads (Expect `413`)
Create a temporary 11 MiB `.txt` file (> default 10 MiB limit):
```powershell
$bigBytes = New-Object byte[] (11 * 1024 * 1024)
[System.IO.File]::WriteAllBytes("$env:TEMP\oversized.txt", $bigBytes)
curl.exe -i -X POST "http://127.0.0.1:8001/api/v1/poems/$POEM_ID/documents" `
  -H "Authorization: Bearer $TOKEN_A" `
  -F "file=@$env:TEMP\oversized.txt;type=text/plain"
```

### Step 13: Test Cross-User Access Restrictions (Expect `404` / `0` items)
Use `User B`'s token against `User A`'s poem and document:
```powershell
curl.exe -i -H "Authorization: Bearer $TOKEN_B" "http://127.0.0.1:8001/api/v1/documents/$DOC_ID"
curl.exe -i -H "Authorization: Bearer $TOKEN_B" "http://127.0.0.1:8001/api/v1/documents/$DOC_ID/passages"
curl.exe -i -X DELETE -H "Authorization: Bearer $TOKEN_B" "http://127.0.0.1:8001/api/v1/documents/$DOC_ID"
curl.exe -s -H "Authorization: Bearer $TOKEN_B" "http://127.0.0.1:8001/api/v1/documents"
```

### Step 14: Delete a Document
```powershell
curl.exe -s -X DELETE -H "Authorization: Bearer $TOKEN_A" "http://127.0.0.1:8001/api/v1/documents/$DOC_ID"
```

### Step 15: Verify Storage Object & Database Records Are Removed
1. Confirm API returns `404` for the deleted document:
   ```powershell
   curl.exe -i -H "Authorization: Bearer $TOKEN_A" "http://127.0.0.1:8001/api/v1/documents/$DOC_ID"
   ```
2. Check Supabase Dashboard -> **Storage -> `poem-sources`** (folder `{user_id}/{poem_id}/{doc_id}/` is removed) and **Table Editor -> `source_documents` & `document_passages`** (rows for `$DOC_ID` are removed).
