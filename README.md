# FinServe NBFC Compliance Copilot

A local RAG portfolio project for a fictional Indian non-banking financial company. The starter library contains nine synthetic policy documents and three additional image-only OCR fixtures can be generated. The demo uses fictional policy and customer-free examples. Regulatory source collection is a separate milestone.

## Quick start on Windows

Prerequisites are PowerShell, `uv` on PATH, and an x64 CPU supporting AVX2. First-time setup downloads Python dependencies, local models, and the Windows llama.cpp runtime into `.local`. Subsequent launches can run offline.

```powershell
.\scripts\bootstrap.ps1
& .local\venv\Scripts\python.exe -m copilot.web
```

Open [the local chat](http://127.0.0.1:8765/). After the first setup, use `./scripts/start-llama.ps1` before launching the app. Pass `-WithOcr` to bootstrap to enable image-only PDFs on Windows. [Two-minute walkthrough and interview notes](docs/demo.md)

## Architecture

```mermaid
flowchart LR
    B[Browser chat] --> S[Local Python server]
    S --> R[BM25 and MiniLM retrieval]
    R --> C[Cross-encoder reranking]
    C --> M[Granite through llama.cpp]
    M --> V[Quote and citation validation]
    V --> B
    S --> D[(Local SQLite)]
    D --> R
```

## Stage 1. Read and cite a fee table

Demo question: **What is the processing fee for a personal loan of INR 75,000?**

1. [Ingestion](copilot/ingest.py) opens the fictional fee schedule PDF, finds the table on page 2, and stores the heading and page alongside the table text.
2. [Retrieval](copilot/retrieval.py) filters out superseded versions, then BM25 ranks the table as the first matching passage.
3. [Answering](copilot/answer.py) compares INR 75,000 to the table bands. It selects the row for amounts above 50,000 through 100,000, inclusive.
4. The response says **INR 899 before applicable taxes** and returns the exact row with the source title, page 2, and section 2.1.

Search the archived catalog with `--archive` to see the old INR 749 rate. Test the band boundary at INR 50,000 and predict which row will be cited before running the query.

## Run on Windows

Prerequisite: PowerShell and `uv` on your PATH. The setup script keeps its downloaded Python runtime, packages, Ollama executable, and models under the repository's ignored `.local` directory.

```powershell
./scripts/setup-local.ps1 -SkipModels
$Python = '.local/venv/Scripts/python.exe'
& $Python -m copilot --inspect
& $Python -m copilot --keyword-only --ask "What is the processing fee for a personal loan of INR 75,000?"
& $Python -m copilot --keyword-only --archive --ask "What was the processing fee for a personal loan of INR 75,000?"
& $Python -m copilot --keyword-only --evaluate data/starter-evaluation.json
```

The keyword-only baseline handles the demo's structured fee lookup and refuses other questions. The five starter checks cover the current rate, boundary amounts, the archived rate, and a question without supporting evidence. They passed with the bundled Python environment during development.

## Stage 2. Search by meaning and rerank the evidence

Demo question: **What must a FinServe recovery agent say when introducing themselves?**

1. BM25 ranks the passages using shared words such as “recovery” and “agent.”
2. MiniLM encodes the question and each passage as vectors and ranks them by cosine similarity.
3. Reciprocal rank fusion adds `1 / (60 + rank)` for each list in which a passage appears. The optional cross-encoder reads the question and each of the top 25 candidates together to rescore them.
4. In the measured run, the top result was **FinServe Collections Code of Conduct, section 4.1**, with this evidence: “A recovery agent introduces themselves by name, gives the agency name and states they represent FinServe Capital.”

```powershell
./scripts/setup-local.ps1 -SkipModels
./scripts/setup-reranker.ps1
$Python = '.local/venv/Scripts/python.exe'
& $Python -m copilot --no-llm --embedding onnx --rerank --search "What must a FinServe recovery agent say when introducing themselves?"
```

### Retrieval benchmark

The 50 labeled synthetic questions include 40 with expected evidence and 10 with no supporting source. Eight questions require evidence from two distinct documents. This benchmark measures ranking and excludes answer generation. The p95 timings exclude source ingestion and model loading.

| Strategy | Recall@5 | MRR@6 | Both sources in top 3 | p95 retrieval |
| --- | ---: | ---: | ---: | ---: |
| Keyword | 100% | 0.975 | 8/8 | 0.2 ms |
| Vector | 100% | 0.975 | 7/8 | 4.2 ms |
| Hybrid | 100% | 0.975 | 8/8 | 5.0 ms |
| Hybrid with cross-encoder | 100% | 0.975 | 8/8 | 68 ms |

For the question that combines an incomplete MSME cash-flow review with a gold packet inventory mismatch, vector search ranked the second source fourth. Hybrid put both sources in the top three. Keyword alone matched hybrid on this small corpus. Reranking added about 63 ms at p95 without improving the measured evidence coverage. The regulatory corpus is substantially larger and needs its own labeled benchmark.

```powershell
& $Python -m copilot --no-llm --embedding onnx --rerank --compare without-reranking --evaluate data/golden-evaluation.json --retrieval-only --report-dir .local/reports/rerank
```

## Stage 3. Generate from retrieved evidence

The Windows demo uses **Granite 3.3 2B with llama.cpp**. The local model selects a quote and a source ID. The app validates both and uses the source's wording in the answer. In the first run, a paraphrase incorrectly named FinServe as the agency. Returning the approved text avoids that kind of unsupported addition.

**Measured answer:** “A recovery agent introduces themselves by name, gives the agency name and states they represent FinServe Capital.” The demo cited **FinServe Collections Code of Conduct, section 4.1** and also included the source's borrower identity check before discussing the balance.

```powershell
./scripts/setup-llama.ps1
$Python = '.local/venv/Scripts/python.exe'
& $Python -m copilot --runtime llama-cpp --embedding onnx --rerank --ask "What must a FinServe recovery agent say when introducing themselves?"
& $Python -m copilot --runtime llama-cpp --embedding onnx --rerank --evaluate data/golden-evaluation.json --report-dir .local/reports/answers
```

After setup, use `./scripts/start-llama.ps1` to start the local model again without downloads. The server listens on loopback and uses zero API keys. Ollama remains available through `./scripts/setup-local.ps1` and `--runtime ollama`.

The calibrated run passed **43 of 50** exact-answer and citation checks on the starter corpus. It passed **10 of 10** refusal cases, up from **4 of 10** before applying a minimum retrieval score and narrowing the evidence sent to Granite. Warm p95 was **1.27 seconds** for this run. The initial cold model request took about **25 seconds**. The thresholds were tuned on these same cases, so separate validation is still needed. Multi-document questions passed **4 of 8** and are the largest remaining weakness in this benchmark.

## RBI corpus and scanned sources

```powershell
./scripts/setup-local.ps1 -SkipModels -WithOcr
./scripts/setup-reranker.ps1
$Python = '.local/venv/Scripts/python.exe'
& $Python scripts/generate_demo_pdfs.py --scans-only
& $Python scripts/fetch_rbi.py
& $Python -m copilot --catalog data/rbi/catalog.json --keyword-only --rerank --search "What is the cooling-off period for a digital loan?"
& $Python -m copilot --catalog data/rbi/catalog.json --document rbi-digital-lending --runtime llama-cpp --embedding onnx --rerank --ask "What do the RBI Digital Lending Directions say about the cooling-off period?"
```

The collection script follows the selected [RBI source pages](data/rbi-sources.json), validates the file format, and records the official URL, version label, issue date, and checksum. This session saved 13 official HTML snapshots because RBI's PDF endpoint served a rejection page. HTML sources cite their section and official URL. The original target of 400 PDF pages is still open.

In the RBI retrieval demo, the first result is **Reserve Bank of India (Digital Lending) Directions, 2025, section 10, Cooling-off period**. The citation links directly to the section anchor. When a question names one direction, `--document` narrows the catalog to it. The broader catalog can surface unrelated policies that use similar terms, such as cooling periods for technical write-offs.

The combined catalog contains 25 documents and 4,098 passages. The three generated scans contain images only. Ingestion tries Tesseract when it is configured or on PATH, and otherwise uses RapidOCR with the English recognizer downloaded by `-WithOcr`. The English recognizer resolved missing word spaces seen with the package's default model.

**OCR demo question:** Who initials the closing register? The local answer was **“A second employee initials the closing register.”** It cited **FinServe Branch Closing Checklist, page 1, section 10.1**. The OCR path was verified using the bundled Python with packages stored under `.local`. The project virtual environment uses the same OCR requirements.

## Stage 4. Browser chat and follow-ups

From the RAG folder, start the model and browser app:

```powershell
./scripts/start-llama.ps1
& .local/venv/Scripts/python.exe -m copilot.web
```

Open [local chat](http://127.0.0.1:8765/). Select **Personal loan fees**, then ask **“And for ₹100,001?”**. The app carries the loan-fee topic forward, shows the search question, and returns **₹1,499 before taxes**. Expand the citation to see the row on page 2, section 2.1. Select **KYC evidence** and ask **“And for a minor?”** to see Granite rewrite a follow-up and retrieve the minor applicant procedure in section 5.2.

The app uses the synthetic catalog by default. Set `--catalog data/rbi/catalog.json` to use the expanded catalog after installing the OCR dependencies. Each tab keeps its conversation in memory. **New chat** or a page refresh clears the transcript. The app sends the last four resolved questions to the local rewrite step as context.

## Stage 5. Document administration and feedback

Open **Documents** in the browser chat and upload [the fictional loan register SOP](data/synthetic/demo-register-upload.html). Enter a title, issuer, version, and effective date. When the document is ready, ask **“When must staff reconcile the FinServe demo loan register?”** The verified demo returned **every Friday** and cited the uploaded document.

Expand the citation, then use **Helpful** or **Needs work** to save a rating and an optional comment. Re-indexing rebuilds the passages from the saved file. Retiring an upload removes it from subsequent searches, and Restore puts it back. The built-in catalog is managed through its JSON file.

The upload limit is 25 MiB. Supported formats are PDF, DOCX, and HTML. The local SQLite database at `.local/library.sqlite` stores uploads, index text, and feedback linked to answer IDs and citation metadata. `--database` selects a separate database for testing. Use `GET /api/feedback` on localhost to review saved feedback.

## Stage 6. Query tracing and answer-quality evaluation

Ask **“What is the complaint acknowledgement deadline, and where should a collector refer a disputed balance?”** and expand **Query trace** under the answer. In the verified run, the Collections Code of Conduct and Grievance Handling Policy ranked first and second. The highest score was **−5.04**, below the **−2.5** confidence cutoff. The app refused, and **Generate 0 ms** confirmed that Granite never received the evidence.

Traces share the answer ID used by feedback. They include the original and rewritten questions, ranked passage IDs and scores, the passages sent to the model, the final citations, stage timings, and token counts when llama.cpp supplies them. The app masks recognizable PAN and Aadhaar patterns before saving trace text and new feedback comments. It stores passage metadata and the answer locally, without duplicating complete source passages or raw prompts in the trace.

```powershell
& .local/venv/Scripts/python.exe -m copilot --runtime llama-cpp --embedding onnx --rerank --evaluate data/golden-evaluation.json --report-dir .local/reports/stage6
```

The rerun passed **43 of 50** cases, including **4 of 8** two-document cases and **10 of 10** refusals. All 16 expected sources for the two-document cases were ranked. Five were filtered before Granite received them, and the other 11 were cited. These results point to candidate selection as the next area to improve. The benchmark uses the same fictional cases used to tune the confidence settings.

## Stage 7. Package and verify the local demo

### Docker Compose

The Compose setup uses x64 Linux containers and CPU inference. Only the web app publishes a host port, bound to `127.0.0.1:8765`. The model server is reachable from the app on the Compose network. Docker stores images in its local engine storage. The model files, source documents, and browser database are bind-mounted from this repository.

```powershell
.\scripts\bootstrap.ps1 -ContainerAssets
Copy-Item .env.example .env
docker compose config --quiet
docker compose up --build --wait
```

Open [the local chat](http://127.0.0.1:8765/). Stop the stack with `docker compose down`. Its database persists in `.local/compose-state`. Use the Windows instructions above for the verified native GPU path.

### Verify a checkout

Launch the local model, then run the app with a separate database for the smoke test:

```powershell
& .local\venv\Scripts\python.exe -m copilot.web --port 8769 --database .local/smoke.sqlite
```

In a second terminal:

```powershell
& .local\venv\Scripts\python.exe -m unittest discover -s tests
& .local\venv\Scripts\python.exe scripts/smoke_local.py --port 8769 --with-admin
```

The smoke test uses synthetic questions and documents. It verifies readiness, both fee amounts and page citations, a Granite answer and its trace, upload, re-index, retire, restore, and saved feedback.

### Known limits

- The starter evaluation passed 43 of 50 cases. Multi-document coverage and an independent evaluation on the larger corpus remain open.
- The collected RBI snapshots are mostly HTML and cite official sections. The brief's original 400 PDF-page target remains open.
- Public RBI downloads, model weights, runtime packages, evaluation outputs, and local databases are ignored by Git.
- The official Compose CLI validated the configuration. A running Docker Engine is needed to verify container startup.
