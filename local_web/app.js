"use strict";

const $ = id => document.getElementById(id);
const local = ["127.0.0.1", "localhost"].includes(location.hostname) && location.protocol === "http:";
const titleId = 1_000_000;
const maxImportBytes = 8_000_000;
const passageKinds = new Set(["heading", "paragraph", "list", "quote", "caption", "code"]);
const state = {
  article: null,
  model: "",
  translations: new Map(),
  translationNodes: new Map(),
  imported: false,
  busy: false,
};

function make(tag, className, content) {
  const node = document.createElement(tag);
  if (className) node.className = className;
  if (content) node.textContent = content;
  return node;
}

function validUrl(value) {
  if (typeof value !== "string" || !value) return "";
  try {
    const parsed = new URL(value);
    return ["http:", "https:"].includes(parsed.protocol) && !parsed.username && !parsed.password ? parsed.href : "";
  } catch {
    return "";
  }
}

function sourceLink(url, label) {
  const href = validUrl(url);
  if (!href) return null;
  const link = make("a", "", label);
  link.href = href;
  link.target = "_blank";
  link.rel = "noopener noreferrer";
  return link;
}

function openLinks(node, links) {
  node.replaceChildren(...links.filter(Boolean));
  node.hidden = !node.childElementCount;
}

function setStatus(message, isError = false) {
  $("job-status").hidden = !message;
  $("status-text").textContent = message;
  $("status-text").classList.toggle("error", isError);
  if (isError || !message) $("progress").hidden = true;
}

async function api(path, data) {
  let response;
  try {
    response = await fetch(path, data === undefined ? {} : {
      method: "POST",
      headers: {"Content-Type": "application/json"},
      body: JSON.stringify(data)
    });
  } catch {
    throw new Error("无法连接本机阅读器，请确认它正在运行。");
  }
  const result = await response.json().catch(() => ({}));
  if (!response.ok) throw new Error(result.error || "本机服务返回异常，请重试。");
  return result;
}

async function detectModels() {
  const select = $("model");
  const previous = select.value;
  $("refresh-models").disabled = true;
  $("service-status").classList.remove("error");
  $("service-status").textContent = "正在检测本机 Ollama…";
  try {
    const {models, preferred} = await api("/api/models");
    if ($("provider").value !== "ollama") return;
    select.replaceChildren(...models.map(name => new Option(name, name)));
    if (!models.length) throw new Error("Ollama 里还没有可用于翻译的模型。");
    select.value = models.includes(previous) ? previous : preferred;
    $("service-status").textContent = "翻译在本机完成。X 原站无法提取时会尝试公开存档。";
  } catch (error) {
    if ($("provider").value !== "ollama") return;
    select.replaceChildren(new Option("未连接到翻译模型", ""));
    $("service-status").classList.add("error");
    $("service-status").textContent = error.message;
  } finally {
    $("refresh-models").disabled = false;
  }
}

function updateControls() {
  const blocks = state.article ? state.article.blocks : [];
  const finished = blocks.length && blocks.every(block => block.kind === "code" || state.translations.has(block.id))
    && state.translations.has(titleId);
  for (const id of ["generate", "import-button", "model", "provider", "openai-model", "api-key"]) $(id).disabled = state.busy;
  $("export-html").disabled = state.busy || !finished;
  $("export-json").disabled = state.busy || !finished;
}

function renderPassage(block) {
  const row = make("section", "passage");
  if (block.kind === "code") {
    const code = make("pre");
    code.append(make("code", "", block.text));
    row.append(code);
  } else {
    const pair = make("div", "pair");
    const tag = ({heading: "h3", quote: "blockquote"})[block.kind] || "p";
    const prefix = block.kind === "list" ? "• " : "";
    const original = make(tag, "en", prefix + block.text);
    original.lang = "en";
    const translation = state.translations.get(block.id);
    const chinese = make(tag, translation ? "zh" : "zh waiting", translation ? prefix + translation : "等待翻译…");
    chinese.lang = "zh-CN";
    state.translationNodes.set(block.id, {node: chinese, prefix});
    pair.append(original, chinese);
    row.append(pair);
  }
  const references = (block.links || []).map(link => sourceLink(link.url, link.text || link.url)).filter(Boolean);
  if (references.length) {
    const group = make("div", "references");
    group.append(make("span", "", "段落出处"), ...references);
    row.append(group);
  }
  return row;
}

function updateTitles() {
  const translation = state.translations.get(titleId) || "";
  $("translated-title").textContent = translation === state.article.title ? "" : translation;
  $("translated-title").hidden = !$("translated-title").textContent;
}

function renderArticle() {
  const article = state.article;
  const {blocks} = article;
  $("article-title").textContent = article.title;
  updateTitles();
  $("metadata").textContent = [article.author, article.date].filter(Boolean).join(" · ");
  $("metadata").hidden = !$("metadata").textContent;
  openLinks($("source-links"), [
    sourceLink(article.sourceUrl, "原文出处"),
    article.extractionUrl && article.extractionUrl !== article.sourceUrl ? sourceLink(article.extractionUrl, "实际读取的正文") : null
  ]);
  $("edition").textContent = `正文 · ${blocks.length} 段`;
  state.translationNodes.clear();
  $("passages").replaceChildren(...blocks.map(renderPassage));
  $("reading").hidden = false;
  updateControls();
}

function* translationBatches(blocks) {
  let batch = [];
  let characters = 0;
  for (const block of blocks) {
    if (batch.length && (batch.length >= 4 || characters + block.text.length > 2400)) {
      yield batch;
      batch = [];
      characters = 0;
    }
    batch.push({id: block.id, text: block.text, kind: block.kind});
    characters += block.text.length;
  }
  if (batch.length) yield batch;
}

async function finishEdition() {
  renderArticle();
  const targets = [
    {id: titleId, text: state.article.title.slice(0, 1000), kind: "heading"},
    ...state.article.blocks.filter(block => block.kind !== "code")
  ];
  const remaining = targets.filter(block => !state.translations.has(block.id));
  let done = targets.length - remaining.length;
  $("progress").max = targets.length;
  $("progress").value = done;
  $("progress").hidden = !remaining.length;
  for (const batch of translationBatches(remaining)) {
    setStatus(`正在翻译 · 已完成 ${done} / ${targets.length} 项（含标题）`);
    const payload = {model: state.model, blocks: batch, provider: state.provider};
    if (state.provider === "openai") payload.apiKey = $("api-key").value.trim();
    const {translations} = await api("/api/translate", payload);
    for (const [rawId, text] of Object.entries(translations)) {
      const id = Number(rawId);
      state.translations.set(id, text);
      if (id === titleId) {
        updateTitles();
      } else {
        const item = state.translationNodes.get(id);
        item.node.textContent = item.prefix + text;
        item.node.classList.remove("waiting");
      }
    }
    done += batch.length;
    $("progress").value = done;
  }
  setStatus("阅读页已生成，可以下载或切换阅读语言。");
  $("progress").hidden = true;
}

async function runJob(work) {
  if (state.busy) return;
  state.busy = true;
  $("retry").hidden = true;
  updateControls();
  try {
    await work();
  } catch (error) {
    setStatus(error.message, true);
    $("retry").hidden = !state.article || state.imported;
  } finally {
    state.busy = false;
    updateControls();
  }
}

$("article-form").addEventListener("submit", event => {
  event.preventDefault();
  const url = $("source").value.trim();
  if (!local) {
    if (!validUrl(url)) {
      setStatus("请输入有效的 HTTP 或 HTTPS 文章链接。", true);
      return;
    }
    const target = new URL("http://127.0.0.1:8765/");
    target.search = new URLSearchParams({url});
    location.assign(target);
    return;
  }

  const alternate = $("alternate").value.trim();
  const text = $("manual-text").value.trim();
  const provider = $("provider").value;
  const model = provider === "openai" ? $("openai-model").value.trim() : $("model").value;
  if (!url && !alternate && !text) {
    setStatus("请输入文章链接，或在备用正文中粘贴正文。", true);
    return;
  }
  if (!model) {
    setStatus("请先选择或填写翻译模型。", true);
    return;
  }
  runJob(async () => {
    state.article = null;
    $("reading").hidden = true;
    $("progress").hidden = true;
    setStatus("正在提取文章正文和出处…");
    const article = await api("/api/extract", {url, alternate, text, title: $("manual-title").value});
    Object.assign(state, {article, provider, model, imported: false, translations: new Map()});
    await finishEdition();
    $("reading").scrollIntoView({behavior: "smooth", block: "start"});
  });
});

$("retry").addEventListener("click", () => runJob(finishEdition));
$("refresh-models").addEventListener("click", detectModels);
$("views").addEventListener("click", event => {
  const selected = event.target.closest("[data-view]");
  if (!selected) return;
  $("passages").dataset.view = selected.dataset.view;
  for (const button of $("views").querySelectorAll("button")) {
    button.setAttribute("aria-pressed", String(button === selected));
  }
});

function snapshot() {
  const {title, author, date, sourceUrl, extractionUrl} = state.article;
  return {
    version: 1,
    title, author, date, sourceUrl, extractionUrl,
    translatedTitle: state.translations.get(titleId) || "",
    blocks: state.article.blocks.map(block => ({...block, translation: state.translations.get(block.id) || ""}))
  };
}

function download(name, mime, content) {
  const object = URL.createObjectURL(new Blob([content], {type: mime}));
  const anchor = make("a");
  anchor.href = object;
  anchor.download = name;
  document.body.append(anchor);
  anchor.click();
  anchor.remove();
  setTimeout(() => URL.revokeObjectURL(object), 3000);
}

function basename() {
  return state.article.title.replace(/[\u0000-\u001f\\/:*?"<>|]/g, " ").trim().slice(0, 70) || "article";
}

$("export-json").addEventListener("click", () => {
  download(basename() + ".reader.json", "application/json;charset=utf-8", JSON.stringify(snapshot(), null, 2));
});
$("export-html").addEventListener("click", async () => {
  try {
    const response = await fetch("./style.css");
    if (!response.ok) throw new Error("读取网页样式失败，请重试。");
    const style = await response.text();
    const title = make("title", "", state.article.title);
    const reading = $("reading").cloneNode(true);
    reading.querySelector(".reading-bar").remove();
    reading.querySelector(".passages").dataset.view = "both";
    const page = '<!doctype html><html lang="zh-CN"><head><meta charset="utf-8">' +
      '<meta name="viewport" content="width=device-width, initial-scale=1">' +
      '<meta name="referrer" content="no-referrer">' +
      title.outerHTML + "<style>" + style + '</style></head><body><main class="wrap">' +
      reading.outerHTML + "</main></body></html>";
    download(basename() + ".html", "text/html;charset=utf-8", page);
  } catch (error) {
    setStatus(error.message, true);
  }
});

function importSnapshot(data) {
  const error = () => new Error("这个文件不是有效的双语阅读文件。");
  if (!data || data.version !== 1 ||
      typeof data.title !== "string" || !data.title.trim() ||
      !Array.isArray(data.blocks) || !data.blocks.length || data.blocks.length > 900) throw error();

  const translations = new Map([[titleId, typeof data.translatedTitle === "string" ? data.translatedTitle : ""]]);
  const seen = new Set();
  const blocks = data.blocks.map(block => {
    if (!block || !Number.isInteger(block.id) || block.id < 1 || block.id > 900 || seen.has(block.id) ||
        !passageKinds.has(block.kind) || typeof block.text !== "string" || !block.text.trim()) throw error();
    if (block.kind !== "code" && (typeof block.translation !== "string" || !block.translation.trim())) throw error();
    seen.add(block.id);
    translations.set(block.id, block.translation);
    const links = Array.isArray(block.links) ? block.links
      .filter(link => link && validUrl(link.url) && typeof link.text === "string")
      .map(link => ({url: link.url, text: link.text})) : [];
    return {id: block.id, kind: block.kind, text: block.text, links};
  });
  const article = {title: data.title, blocks, sourceUrl: validUrl(data.sourceUrl), extractionUrl: validUrl(data.extractionUrl)};
  for (const name of ["author", "date"]) article[name] = typeof data[name] === "string" ? data[name] : "";
  Object.assign(state, {article, translations, imported: true});
  renderArticle();
  $("retry").hidden = true;
  setStatus("阅读文件已打开。");
  $("reading").scrollIntoView({behavior: "smooth", block: "start"});
}

$("import-button").addEventListener("click", () => $("import-file").click());
$("import-file").addEventListener("change", async event => {
  const file = event.target.files[0];
  event.target.value = "";
  if (!file || state.busy) return;
  try {
    if (file.size > maxImportBytes) throw new Error("阅读文件超过 8 MB。");
    importSnapshot(JSON.parse(await file.text()));
  } catch (error) {
    setStatus(error instanceof SyntaxError ? "阅读文件中的 JSON 无法解析。" : error.message, true);
  }
});

if (local) {
  $("provider-panel").hidden = false;
  $("provider").addEventListener("change", () => {
    const cloud = $("provider").value === "openai";
    $("openai-panel").hidden = !cloud;
    $("model-panel").hidden = cloud;
    if (cloud) {
      $("service-status").classList.remove("error");
      $("service-status").textContent = "生成时，标题和待译段落将由本机服务发送至 OpenAI。";
    } else detectModels();
  });
  $("model-panel").hidden = false;
  $("manual-panel").hidden = false;
  const params = new URLSearchParams(location.search);
  const source = validUrl(params.get("url"));
  if (source) $("source").value = source;
  if (params.has("url")) history.replaceState(null, "", location.pathname);
  detectModels();
} else {
  $("generate").textContent = "打开本机生成器";
  $("service-status").textContent = "生成前请先启动本机阅读器。这个页面也可以直接打开已经保存的阅读文件。";
}
