"""Serve the browser chat on localhost using the existing RAG pipeline."""
import argparse
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import json
from pathlib import Path
from threading import Lock
from urllib.parse import urlsplit

from .answer import answer
from .conversation import MAX_HISTORY, MAX_QUESTION, standalone_question
from .encoder import Encoder
from .ingest import DATA, load_passages
from .local_model import LlamaCpp
from .reranker import Reranker

ASSETS = Path(__file__).with_name("web_assets")
STATIC = {
    "/": ("index.html", "text/html; charset=utf-8"),
    "/chat.css": ("chat.css", "text/css; charset=utf-8"),
    "/chat.js": ("chat.js", "text/javascript; charset=utf-8"),
}


class Chat:
    def __init__(self, passages, model, encoder, reranker):
        self.passages = passages
        self.model = model
        self.encoder = encoder
        self.reranker = reranker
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
        with self.inference_lock:
            query = standalone_question(question.strip(), history, self.model)
            passages = self.passages
            result = answer(query, passages, self.model, encoder=self.encoder,
                            reranker=self.reranker)
        return {**result, "search_question": query}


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
        if route != "/api/chat":
            self.send_json({"error": "Endpoint not found."}, 404)
            return
        if self.headers.get_content_type() != "application/json":
            self.send_json({"error": "Use application/json."}, 415)
            return
        try:
            size = int(self.headers.get("Content-Length", "0"))
            limit = 32768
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
            result = self.server.chat.ask(payload)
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
    args = parser.parse_args()
    chat = Chat(list(load_passages(args.catalog)), LlamaCpp(), Encoder(), Reranker())
    with ThreadingHTTPServer(("127.0.0.1", args.port), ChatHandler) as server:
        server.chat = chat
        print(f"Local chat: http://127.0.0.1:{server.server_port}", flush=True)
        try:
            server.serve_forever()
        except KeyboardInterrupt:
            pass


if __name__ == "__main__":
    main()
