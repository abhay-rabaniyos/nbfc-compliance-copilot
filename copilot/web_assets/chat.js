"use strict";

const byId = id => document.getElementById(id);
const composer = byId("composer");
const question = byId("question");
const messages = byId("messages");
const status = byId("status");
const send = byId("send");
const reset = byId("reset");
const prompts = [...document.querySelectorAll("[data-prompt]")];
let history = [];

function element(tag, text, className) {
  const item = document.createElement(tag);
  if (text !== undefined) item.textContent = text;
  if (className) item.className = className;
  return item;
}

function addTurn(role, text) {
  const turn = element("article", undefined, "turn " + role);
  turn.append(element("h2", role === "user" ? "You" : "Copilot"), element("p", text));
  messages.append(turn);
  return turn;
}

function addCitation(turn, citation, index) {
  const details = element("details");
  const location = [citation.page ? "page " + citation.page : "", citation.section].filter(Boolean);
  details.append(
    element("summary", "[" + (index + 1) + "] " + [citation.title, ...location].join(" · ")),
    element("blockquote", citation.quote)
  );
  if (citation.source_url) {
    const url = new URL(citation.source_url);
    if (url.protocol === "https:" && ["www.rbi.org.in", "rbi.org.in", "rbidocs.rbi.org.in"].includes(url.hostname)) {
      const link = element("a", "Open RBI source");
      link.href = url.href;
      link.target = "_blank";
      link.rel = "noopener noreferrer";
      details.append(link);
    }
  }
  turn.append(details);
}

async function ask(text) {
  if (!text || send.disabled) return;
  send.disabled = reset.disabled = true;
  byId("welcome").hidden = true;
  status.classList.remove("error");
  status.textContent = "Searching the local policy library…";
  question.value = "";
  const pending = addTurn("user", text);
  pending.scrollIntoView({ block: "nearest" });
  try {
    const response = await fetch("/api/chat", {
      method: "POST", headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ question: text, history })
    });
    const result = await response.json();
    if (!response.ok) throw new Error(result.error);
    const turn = addTurn("assistant", result.answer);
    if (result.search_question !== text) {
      turn.append(element("p", "Searched for “" + result.search_question + "”", "query"));
    }
    result.citations.forEach((citation, index) => addCitation(turn, citation, index));
    if (result.answer_id) {
      addTrace(turn, result.answer_id);
      addFeedback(turn, result.answer_id);
    }
    history = [...history, result.search_question].slice(-4);
    status.textContent = "";
    turn.scrollIntoView({ block: "nearest" });
  } catch (error) {
    pending.remove();
    byId("welcome").hidden = messages.childElementCount > 0;
    if (!question.value.trim()) question.value = text;
    status.classList.add("error");
    status.textContent = error.message || "The request failed. Try again.";
  } finally {
    send.disabled = reset.disabled = false;
    question.focus({ preventScroll: true });
  }
}

composer.addEventListener("submit", event => {
  event.preventDefault();
  ask(question.value.trim());
});
prompts.forEach(button => button.addEventListener("click", () => ask(button.dataset.prompt)));
reset.addEventListener("click", () => {
  history = [];
  messages.replaceChildren();
  byId("welcome").hidden = false;
  question.value = "";
  status.textContent = "";
  status.classList.remove("error");
  question.focus();
});
