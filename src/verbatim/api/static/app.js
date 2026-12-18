"use strict";

const chat = document.getElementById("chat");
const form = document.getElementById("form");
const box = document.getElementById("question");
const send = document.getElementById("send");
const status = document.getElementById("status");
const pet = document.getElementById("pet");
const EURLEX = "https://eur-lex.europa.eu/";
const EXAMPLES = [
  "Since when does the GDPR apply?",
  "Who is a deployer under the AI Act?",
  "Is emotion recognition at work allowed under the AI Act?",
];
// The static demo (GitHub Pages) has no server. It shows stored answers after a short pause.
const STATIC = (document.querySelector('meta[name="verbatim-mode"]') || {}).content === "static";
const DEMO_SECONDS = 3;
let demo = [];
let busy = false;
let petTimer = 0;

const sleep = (ms) => new Promise((resolve) => window.setTimeout(resolve, ms));

function setPet(state, hold) {
  // A state with a hold falls back to idle after that many milliseconds.
  window.clearTimeout(petTimer);
  pet.setAttribute("class", "pet s-" + state);
  if (hold) petTimer = window.setTimeout(() => setPet("idle"), hold);
}

function el(tag, text, className) {
  const node = document.createElement(tag);
  if (text !== undefined) node.textContent = text;
  if (className) node.className = className;
  return node;
}

function say(className) {
  const bubble = el("div", undefined, "msg " + className);
  chat.append(bubble);
  return bubble;
}

function scrollDown() {
  chat.scrollTop = chat.scrollHeight;
}

function citation(c) {
  const details = el("details");
  details.append(el("summary", c.act + " " + c.ref));
  details.append(el("blockquote", c.quote));
  // Only links to EUR-Lex are made clickable.
  if (c.url.startsWith(EURLEX)) {
    const a = el("a", "Open the text on EUR-Lex", "cite-link");
    a.href = c.url;
    a.rel = "noopener noreferrer";
    a.target = "_blank";
    details.append(a);
  }
  return details;
}

function showAnswer(data) {
  const bubble = say("bot");
  if (data.abstention) {
    bubble.append(el("p", "I cannot answer this reliably. " + data.abstention_reason));
  }
  for (const statement of data.statements) {
    const block = el("div", undefined, "statement");
    block.append(el("p", statement.text));
    for (const c of statement.citations) block.append(citation(c));
    bubble.append(block);
  }
  if (data.statements.length) bubble.append(el("p", data.check_note, "muted"));
  if (data.rejected_citations) {
    bubble.append(el("p", data.rejected_citations + " citation(s) failed the check and were removed.", "muted"));
  }
  bubble.append(el("p", data.disclaimer, "muted"));
  if (data.statements.length) setPet("found", 4000);
  else setPet("refuse", 4000);
}

function showError(text) {
  say("bot").append(el("p", text, "error"));
  setPet("refuse", 4000);
}

function welcome() {
  const bubble = say("bot");
  const greeting = STATIC
    ? "Hello, I am Para. This demo shows stored answers to questions from the evaluation. Pick one. Every statement comes with a quote that was checked against the legal text."
    : "Hello, I am Para. Ask me about the EU AI Act or the GDPR. Every statement comes with a quote that was checked against the legal text.";
  bubble.append(el("p", greeting));
  const chips = el("div", undefined, "chips");
  const questions = STATIC ? demo.map((d) => d.question) : EXAMPLES;
  for (const example of questions) {
    const chip = el("button", example, "chip");
    chip.type = "button";
    chip.addEventListener("click", () => ask(example));
    chips.append(chip);
  }
  bubble.append(chips);
}

async function ask(question) {
  question = question.trim();
  if (!question || busy) return;
  busy = true;
  send.disabled = true;
  say("me").append(el("p", question));
  box.value = "";
  status.textContent = STATIC
    ? "Looking up the stored answer."
    : "Searching the law and checking the quotes. This can take a minute.";
  setPet("thinking");
  scrollDown();
  try {
    if (STATIC) {
      const example = demo.find((d) => d.question === question);
      await sleep(DEMO_SECONDS * 1000);
      if (example) showAnswer(example.response);
      else showError("This demo only has stored answers. Run it locally to ask your own questions.");
      return;
    }
    const response = await fetch("/ask", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ question }),
    });
    const data = await response.json();
    if (!response.ok) {
      const detail = Array.isArray(data.detail)
        ? data.detail.map((d) => d.msg.replace(/^Value error, /, "")).join(" ")
        : data.detail;
      showError(detail || "Something went wrong.");
    } else {
      showAnswer(data);
    }
  } catch {
    showError("The service could not be reached.");
  } finally {
    status.textContent = "";
    busy = false;
    send.disabled = STATIC;
    scrollDown();
    if (!STATIC) box.focus();
  }
}

form.addEventListener("submit", (event) => {
  event.preventDefault();
  ask(box.value);
});
box.addEventListener("keydown", (event) => {
  if (event.key === "Enter" && !event.shiftKey) {
    event.preventDefault();
    ask(box.value);
  }
});

async function start() {
  if (STATIC) {
    try {
      const response = await fetch("examples.json");
      demo = (await response.json()).examples;
    } catch {
      demo = [];
    }
    document.getElementById("static-note").hidden = false;
    box.disabled = true;
    box.placeholder = "Free questions need the local version, see the note below";
    send.disabled = true;
  }
  welcome();
}

start();
