# FinServe NBFC Compliance Copilot

A local RAG portfolio project for a fictional Indian non-banking financial company. The starter library contains nine synthetic policy documents and three additional image-only OCR fixtures can be generated. The demo uses fictional policy and customer-free examples. Regulatory source collection is a separate milestone.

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
