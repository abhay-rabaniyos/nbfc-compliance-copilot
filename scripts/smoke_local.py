"""Exercise a local demo server and optionally save its synthetic transcript."""
import argparse
from base64 import b64encode
import json
from pathlib import Path
from urllib.request import ProxyHandler, Request, build_opener
from uuid import uuid4

ROOT = Path(__file__).resolve().parents[1]


def verify(condition, message):
    if not condition:
        raise RuntimeError(message)


def smoke(port, *, with_admin=False):
    base = f"http://127.0.0.1:{port}"
    client = build_opener(ProxyHandler({}))

    def request(route, payload=None, raw=False):
        data = None if payload is None else json.dumps(payload).encode()
        headers = {"Content-Type": "application/json"} if payload is not None else {}
        with client.open(Request(base + route, data=data, headers=headers), timeout=120) as response:
            return response.read() if raw else json.load(response)

    def ask(question, history=None):
        return request("/api/chat", {"question": question, "history": history or []})

    verify(request("/health")["status"] == "ready", "The local model is not ready.")
    verify(b"FinServe Compliance Copilot" in request("/", raw=True), "Browser page not found.")
    fee_question = "What is the processing fee for a personal loan of INR 75,000?"
    fee = ask(fee_question)
    verify("INR 899" in fee["answer"] and fee["citations"][0]["page"] == 2, "Wrong initial fee.")
    followup = ask("And for 100,001?", [fee_question])
    verify("INR 1,499" in followup["answer"] and followup["citations"][0]["page"] == 2,
           "Wrong fee follow-up or citation.")
    recovery = ask("What must a FinServe recovery agent say when introducing themselves?")
    verify(any(source["document"] == "collections" for source in recovery["citations"]),
           "Recovery answer did not cite the collections policy.")
    trace = request("/api/traces/" + recovery["answer_id"])
    verify(trace["sent"] and trace["cited"] and trace["timing"]["generation_ms"] > 0,
           "Model trace is missing evidence or timing.")

    report = {"fee": fee, "followup": followup, "recovery": recovery, "trace": trace}
    if with_admin:
        content = (ROOT / "data/synthetic/demo-register-upload.html").read_bytes()
        content += f"\n<!-- Smoke demo {uuid4().hex} -->\n".encode()
        uploaded = request("/api/documents", {
            "filename": "demo-register.html", "title": "FinServe Demo Loan Register SOP (smoke)",
            "issuer": "FinServe Capital", "effective_date": "2026-01-01",
            "version": "1.0", "document_type": "SOP", "content": b64encode(content).decode(),
        })["id"]

        def manage(action):
            request("/api/documents/manage", {"id": uploaded, "action": action})

        try:
            manage("reindex")
            register_question = "When must staff reconcile the FinServe demo loan register?"
            register = ask(register_question)
            verify("every Friday" in register["answer"] and any(
                source["document"] == uploaded for source in register["citations"]
            ), "The uploaded source did not support the answer.")
            request("/api/feedback", {
                "answer_id": register["answer_id"], "rating": "helpful", "comment": "Synthetic smoke check.",
            })
            feedback = request("/api/feedback")["feedback"]
            verify(any(row["answer_id"] == register["answer_id"] for row in feedback),
                   "Feedback did not persist.")
            manage("retire")
            verify(not any(source["document"] == uploaded for source in ask(register_question)["citations"]),
                   "Retired source is still searchable.")
            manage("restore")
            documents = request("/api/documents")["documents"]
            verify(any(doc["id"] == uploaded and doc["status"] == "ready" for doc in documents),
                   "Restored upload is not ready.")
            report["uploaded_policy"] = register
            report["feedback_saved"] = True
        finally:
            manage("retire")
    return report


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--port", type=int, default=8765)
    parser.add_argument("--with-admin", action="store_true",
                        help="Use a dedicated smoke database. Saves synthetic uploads and feedback.")
    parser.add_argument("--output", type=Path)
    args = parser.parse_args()
    report = smoke(args.port, with_admin=args.with_admin)
    if args.output:
        args.output.parent.mkdir(parents=True, exist_ok=True)
        args.output.write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")
    print("PASS: local model, browser route, fee follow-up, grounded answer and query trace."
          + (" Upload, re-index, retire, restore and feedback passed." if args.with_admin else ""))


if __name__ == "__main__":
    main()
