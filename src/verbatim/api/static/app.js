"use strict";

const form = document.getElementById("form");
const box = document.getElementById("question");
const send = document.getElementById("send");
const status = document.getElementById("status");
const answer = document.getElementById("answer");
const EURLEX = "https://eur-lex.europa.eu/";

function el(tag, text, className) {
  const node = document.createElement(tag);
  if (text !== undefined) node.textContent = text;
  if (className) node.className = className;
  return node;
}

function link(url, text) {
  // Only links to EUR-Lex are made clickable.
  if (!url.startsWith(EURLEX)) return el("span", text);
  const a = el("a", text);
  a.href = url;
  a.rel = "noopener noreferrer";
  a.target = "_blank";
  return a;
}

function render(data) {
  answer.replaceChildren();
  if (data.abstention) {
    answer.append(el("p", "No reliable answer. " + data.abstention_reason));
  }
  for (const statement of data.statements) {
    const block = el("div", undefined, "statement");
    block.append(el("p", statement.text));
    for (const c of statement.citations) {
      const cite = el("div", undefined, "cite");
      cite.append(link(c.url, c.act + " " + c.ref));
      cite.append(el("blockquote", c.quote));
      block.append(cite);
    }
    answer.append(block);
  }
  if (data.statements.length) answer.append(el("p", data.check_note, "muted"));
  if (data.rejected_citations) {
    answer.append(el("p", data.rejected_citations + " citation(s) failed the check and were removed.", "muted"));
  }
  answer.append(el("p", data.disclaimer, "muted"));
}

form.addEventListener("submit", async (event) => {
  event.preventDefault();
  send.disabled = true;
  status.className = "";
  status.textContent = "Searching the law and checking the quotes. This can take a minute.";
  try {
    const response = await fetch("/ask", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ question: box.value }),
    });
    const data = await response.json();
    if (!response.ok) {
      status.className = "error";
      const detail = Array.isArray(data.detail) ? data.detail.map((d) => d.msg.replace(/^Value error, /, "")).join(" ") : data.detail;
      status.textContent = detail || "Something went wrong.";
      return;
    }
    status.textContent = "";
    render(data);
  } catch {
    status.className = "error";
    status.textContent = "The service could not be reached.";
  } finally {
    send.disabled = false;
  }
});
