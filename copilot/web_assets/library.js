"use strict";

const library = byId("library");
const documentToggle = byId("documents");
const uploadForm = byId("upload-form");
const libraryStatus = byId("library-status");

async function api(path, payload) {
  const response = await fetch(path, payload === undefined ? {} : {
    method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(payload)
  });
  const result = await response.json();
  if (!response.ok) throw new Error(result.error);
  return result;
}

function button(label, handler) {
  const control = element("button", label);
  control.type = "button";
  control.addEventListener("click", handler);
  return control;
}

async function refreshDocuments() {
  const result = await api("/api/documents");
  const list = byId("document-list");
  list.replaceChildren();
  for (const document of result.documents) {
    const row = element("li");
    const info = element("div");
    info.append(element("strong", document.title),
      element("div", [document.issuer, document.document_type, "v" + document.version, document.effective_date,
                      document.status, document.chunks + " passages"].join(" · ")));
    const controls = element("div", undefined, "document-actions");
    for (const [label, action] of [["Re-index", "reindex"], document.status === "ready"
                                  ? ["Retire", "retire"] : ["Restore", "restore"]]) {
      controls.append(button(label, async event => {
        const control = event.currentTarget;
        control.disabled = true;
        libraryStatus.textContent = action === "reindex" ? "Re-indexing…" : "Updating library…";
        try {
          await api("/api/documents/manage", { id: document.id, action });
          await refreshDocuments();
          libraryStatus.textContent = "Library updated.";
        } catch (error) {
          libraryStatus.textContent = error.message;
          control.disabled = false;
        }
      }));
    }
    row.append(info, controls);
    list.append(row);
  }
}

documentToggle.addEventListener("click", async () => {
  library.hidden = !library.hidden;
  documentToggle.setAttribute("aria-expanded", String(!library.hidden));
  if (library.hidden) return;
  try {
    await refreshDocuments();
  } catch (error) {
    libraryStatus.textContent = error.message;
  }
});

function encodeFile(file) {
  return new Promise((resolve, reject) => {
    const reader = new FileReader();
    reader.onload = () => resolve(reader.result.split(",", 2)[1]);
    reader.onerror = () => reject(new Error("The selected file could not be read."));
    reader.readAsDataURL(file);
  });
}

uploadForm.addEventListener("submit", async event => {
  event.preventDefault();
  const fields = Object.fromEntries(new FormData(uploadForm));
  const file = fields.file;
  if (file.size > 25 * 1024 * 1024) {
    libraryStatus.textContent = "Choose a file up to 25 MiB.";
    return;
  }
  const submit = uploadForm.querySelector("button");
  submit.disabled = true;
  libraryStatus.textContent = "Indexing the selected document…";
  try {
    delete fields.file;
    await api("/api/documents", { ...fields, filename: file.name, content: await encodeFile(file) });
    uploadForm.reset();
    await refreshDocuments();
    libraryStatus.textContent = "Document ready. You can ask about it in chat.";
  } catch (error) {
    libraryStatus.textContent = error.message;
  } finally {
    submit.disabled = false;
  }
});

function addFeedback(turn, answerId) {
  const row = element("div", undefined, "feedback");
  const comment = element("input");
  comment.placeholder = "Comment (optional)";
  comment.setAttribute("aria-label", "Feedback comment");
  comment.maxLength = 1000;
  const message = element("span");
  message.setAttribute("role", "status");
  const controls = [["Helpful", "helpful"], ["Needs work", "unhelpful"]].map(([label, rating]) =>
    button(label, async () => {
      controls.forEach(control => { control.disabled = true; });
      try {
        await api("/api/feedback", { answer_id: answerId, rating, comment: comment.value });
        message.textContent = "Feedback saved.";
      } catch (error) {
        message.textContent = error.message;
      } finally {
        controls.forEach(control => { control.disabled = false; });
      }
    })
  );
  row.append(comment, ...controls, message);
  turn.append(row);
}
