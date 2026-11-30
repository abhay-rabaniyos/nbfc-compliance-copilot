"""Serve the browser chat on localhost using the existing RAG pipeline."""
import argparse
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import json
import os
from pathlib import Path
from threading import Lock
from time import perf_counter
from urllib.parse import urlsplit

from .answer import answer
from .conversation import MAX_HISTORY, MAX_QUESTION, standalone_question
from .encoder import Encoder
from .ingest import DATA, LOCAL, load_passages
from .library import Library, UPLOAD_LIMIT
from .local_model import LlamaCpp
from .reranker import Reranker
from .tracing import elapsed

ASSETS = Path(__file__).with_name("web_assets")
STATIC = {
    "/": ("index.html", "text/html; charset=utf-8"),
    "/chat.css": ("chat.css", "text/css; charset=utf-8"),
    "/chat.js": ("chat.js", "text/javascript; charset=utf-8"),
    "/library.js": ("library.js", "text/javascript; charset=utf-8"),
}


class Chat:
    def __init__(self, passages, model, encoder, reranker, library=None):
        self.passages = passages
        self.model = model
        self.encoder = encoder
        self.reranker = reranker
        self.library = library
        self.inference_lock = Lock()

    def ask(self, payload):
        if not isinstance(payload, dict):
            raise ValueError("Send a JSON object.")
        question = payload.get("question")
        history = payload.get("history", [])
        if not isinstance(question, str) or not 0 < len(question.strip()) <= MAX_QUESTION:
            raise ValueError(f"Enter a question of up to {MAX_QUESTION} characters.")
        if not isinstance(history, list) or len(history) > MAX_HISTORY or any(
            not isinstance(turn, str) or not 0 < len(turn.strip()) <= MAX_QUESTION for turn in history
        ):
            raise ValueError("Invalid conversation history.")
        trace = {"question": question.strip(), "chat_model": getattr(self.model, "chat_model", None)}
        start = perf_counter()
        with self.inference_lock:
            rewrite_start = perf_counter()
            trace["queue_ms"] = elapsed(start)
            query = standalone_question(question.strip(), history, self.model)
            trace["rewrite_ms"] = elapsed(rewrite_start)
            trace["search_question"] = query
            passages = self.passages + (self.library.passages() if self.library else [])
            result = answer(query, passages, self.model, encoder=self.encoder,
                            reranker=self.reranker, trace=trace)
        trace.update(answer=result["answer"], total_ms=elapsed(start))
        answer_id = self.library.record_answer(result["citations"], trace) if self.library else None
        return {**result, "search_question": query, "answer_id": answer_id}


class ChatHandler(BaseHTTPRequestHandler):
    def send_body(self, status, content, content_type):
        self.send_response(status)
        self.send_header("Content-Type", content_type)
        self.send_header("Content-Length", str(len(content)))
        self.send_header("Cache-Control", "no-store")
        self.send_header("X-Content-Type-Options", "nosniff")
        self.send_header("Content-Security-Policy",
                         "default-src 'self'; base-uri 'none'; frame-ancestors 'none'; form-action 'self'")
        self.end_headers()
        self.wfile.write(content)

    def send_json(self, data, status=200):
        self.send_body(status, json.dumps(data).encode(), "application/json; charset=utf-8")

    def local_host(self):
        port = self.server.server_port
        return self.headers.get("Host") in {f"127.0.0.1:{port}", f"localhost:{port}"}

    def do_GET(self):
        if not self.local_host():
            self.send_json({"error": "Open the chat from localhost."}, 403)
            return
        route = urlsplit(self.path).path
        if route == "/health":
            ready = self.server.chat.model.healthy()
            self.send_json({"status": "ready" if ready else "starting"}, 200 if ready else 503)
            return
        if route.startswith("/api/traces/"):
            trace = self.server.chat.library.trace(route.removeprefix("/api/traces/"))
            self.send_json(trace if trace else {"error": "Trace not found."}, 200 if trace else 404)
            return
        if route == "/api/documents":
            self.send_json({"documents": self.server.chat.library.documents()})
            return
        if route == "/api/feedback":
            self.send_json({"feedback": self.server.chat.library.feedback()})
            return
        asset = STATIC.get(route)
        if not asset:
            self.send_json({"error": "Page not found."}, 404)
            return
        filename, content_type = asset
        self.send_body(200, (ASSETS / filename).read_bytes(), content_type)

    def do_POST(self):
        origin = self.headers.get("Origin")
        if not self.local_host() or (origin and origin != f"http://{self.headers.get('Host')}"):
            self.send_json({"error": "Send chat requests from the local app."}, 403)
            return
        route = self.path
        if route not in {"/api/chat", "/api/documents", "/api/documents/manage", "/api/feedback"}:
            self.send_json({"error": "Endpoint not found."}, 404)
            return
        if self.headers.get_content_type() != "application/json":
            self.send_json({"error": "Use application/json."}, 415)
            return
        try:
            size = int(self.headers.get("Content-Length", "0"))
            limit = 4 * ((UPLOAD_LIMIT + 2) // 3) + 4096 if route == "/api/documents" else 32768
            if size > limit:
                self.send_json({"error": "The request exceeds the allowed size."}, 413)
                return
            if size <= 0:
                raise ValueError("Invalid chat request size.")
            payload = json.loads(self.rfile.read(size))
            if not isinstance(payload, dict):
                raise ValueError("Send a JSON object.")
        except ValueError:
            self.send_json({"error": "Invalid JSON chat request."}, 400)
            return
        try:
            chat = self.server.chat
            if route == "/api/chat":
                result = chat.ask(payload)
            elif route == "/api/documents":
                result = {"id": chat.library.upload(payload)}
            elif route == "/api/documents/manage":
                chat.library.manage(payload.get("id"), payload.get("action"))
                result = {"saved": True}
            else:
                chat.library.rate(payload)
                result = {"saved": True}
        except ValueError as error:
            self.send_json({"error": str(error)}, 400)
        except (RuntimeError, OSError):
            self.send_json({"error": "Local inference failed. Check that llama.cpp is running and try again."}, 503)
        else:
            self.send_json(result)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--catalog", type=Path, default=DATA / "catalog.json")
    parser.add_argument("--port", type=int, default=8765)
    parser.add_argument("--bind", choices=("127.0.0.1", "0.0.0.0"), default="127.0.0.1")
    parser.add_argument("--database", type=Path, default=LOCAL / "library.sqlite")
    args = parser.parse_args()
    if args.bind != "127.0.0.1" and os.environ.get("COPILOT_LLAMA_HOST") != "llama":
        parser.error("Non-loopback binding is reserved for the Compose service.")
    chat = Chat(list(load_passages(args.catalog)), LlamaCpp(), Encoder(), Reranker(),
                Library(args.database))
    with ThreadingHTTPServer((args.bind, args.port), ChatHandler) as server:
        server.chat = chat
        print(f"Local chat: http://127.0.0.1:{server.server_port}", flush=True)
        try:
            server.serve_forever()
        except KeyboardInterrupt:
            pass


if __name__ == "__main__":
    main()
