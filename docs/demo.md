# FinServe Compliance Copilot demo

FinServe is a fictional NBFC. The portfolio demo uses generated internal policies and a separate collection of public RBI sources.

[Open the two-minute animated replay](demo.gif). Its answers are drawn from a verified local smoke test and the starter evaluation.

## Two-minute walkthrough

| Time | Action | What to explain |
| --- | --- | --- |
| 0:00–0:20 | Start the local model and open the chat. | The app and Granite run on the same machine. The demo can run offline after provisioning. |
| 0:20–0:45 | Ask for the processing fee on a ₹75,000 personal loan. Follow up with “And for ₹100,001?” | The reply moves from ₹899 to ₹1,499. Expand the page 2 citation to show the inclusive fee band. |
| 0:45–1:05 | Ask how a recovery agent should introduce themselves. Expand **Query trace**. | Hybrid search ranks passages, the reranker scores them, and Granite selects an evidence quote. The app validates that quote before displaying it. |
| 1:05–1:35 | Upload the [demo register SOP](../data/synthetic/demo-register-upload.html) from **Documents**. Ask when staff reconcile the register and mark the answer Helpful. | The new source answers “every Friday.” The upload, citations, trace and feedback stay local. |
| 1:35–2:00 | Ask for both the complaint acknowledgement deadline and the disputed-balance referral. Open **Query trace**. | The right policies were ranked, but the highest score fell below the confidence cutoff. The trace identified where the evidence was lost. |

## Interview notes

- **Problem.** Staff need to find the applicable source across internal procedures and public regulations and confirm the answer quickly.
- **Approach.** The project combines keyword and embedding search, rescores candidates with a cross-encoder, and uses a local Granite model to select quotes. The fee example checks the principal against the retrieved table.
- **What failed first.** Granite gave the right citation while adding an unsupported agency name. The current answer flow displays the verified source wording.
- **What we measured.** The fictional starter benchmark passed 43 of 50 cases, including all 10 refusal cases and 4 of 8 two-document cases. Five expected passages were removed between retrieval and answer generation.
- **What to test next.** Split compound questions into evidence needs. Measure the change in multi-document coverage and refusal accuracy on a held-out set.

Run `python scripts/smoke_local.py --with-admin --output .local/reports/stage7-demo.json` against a demo server using a separate SQLite database. This exercises the same local chat, citations, trace, upload, and feedback endpoints.
