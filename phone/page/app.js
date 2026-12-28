const $ = s => document.querySelector(s), $$ = s => [...document.querySelectorAll(s)]
let lines = {}, about = {}, tab = "download", link = null, looking = 0, version = 0, rows = [], retry = 300
const picked = { convert: null, compress: null }

// --- talking to the engine

async function call(what, body = {}) {
  try {
    const r = await fetch(what, { method: "POST", body: JSON.stringify(body) })
    return await r.json()
  } catch { return { error: "Grab isn't answering. Close it and open it again." } }
}

// the android or iphone side. nothing there when testing on a pc
async function native(what, arg = "") {
  if (window.Phone) return window.Phone.call(what, String(arg))
  const ios = window.webkit?.messageHandlers?.grab
  return ios ? ios.postMessage([what, String(arg)]) : null
}

async function listen() {
  for (;;) {
    try {
      const s = await (await fetch("state?v=" + version)).json()
      version = s.v; rows = s.rows; retry = 300
      s.solve.forEach(solve)
      draw()
    } catch { await new Promise(r => setTimeout(r, retry = Math.min(retry * 2, 3000))) }
  }
}

const solving = new Set(), box = $("#box")
let ready
const boxReady = new Promise(r => ready = r)
async function solve(id) {
  if (solving.has(id)) return
  solving.add(id)
  try {
    const code = await (await fetch("solve/" + id)).text()
    await boxReady
    box.contentWindow.postMessage({ id, code }, "*")
  } catch { solving.delete(id) }  // comes up again with the next state
}
addEventListener("message", e => {
  if (e.source !== box.contentWindow) return
  if (e.data.ready) return ready()
  if (solving.has(e.data.id)) call("answer", { id: e.data.id, out: e.data.out, error: e.data.error })
})
box.src = "box.html"  // not in the html, it could be ready before anything listens

// --- small stuff

function svg(name, size = 22) {
  const s = document.createElementNS("http://www.w3.org/2000/svg", "svg"), p = document.createElementNS(s.namespaceURI, "path")
  for (const [k, v] of Object.entries({ width: size, height: size, viewBox: "2.4 2.4 19.2 19.2", fill: "none", stroke: "currentColor", "stroke-width": 1.5, "stroke-linecap": "round", "stroke-linejoin": "round", "aria-hidden": "true" })) s.setAttribute(k, v)
  p.setAttribute("d", lines[name] || "")
  s.append(p)
  return s
}

function el(tag, props = {}, ...kids) {
  const n = Object.assign(document.createElement(tag), props)
  n.append(...kids.filter(k => k != null && k !== ""))
  return n
}

const button = (icon, text, onclick, className = "soft") => el("button", { type: "button", className, onclick }, icon ? svg(icon, 19) : "", text)
const iconButton = (icon, label, onclick) => { const b = el("button", { type: "button", className: "round", onclick }, svg(icon, 21)); b.ariaLabel = label; return b }

let toastTimer
function toast(text) {
  $("#toast").textContent = text; $("#toast").classList.add("on")
  clearTimeout(toastTimer); toastTimer = setTimeout(() => $("#toast").classList.remove("on"), 2600)
}

const waitCard = text => el("div", { className: "wait" }, el("div", { className: "spin" }), text)
const show = (card, ...kids) => { card.replaceChildren(...kids.filter(Boolean)); card.hidden = !kids.length }

function choose(list, start, onpick, className) {
  const wrap = el("div", { className })
  wrap.append(...list.map(([value, text]) => {
    const b = el("button", { type: "button", textContent: text })
    b.dataset.value = value
    b.onclick = () => { mark(value); onpick(value) }
    return b
  }))
  const mark = value => [...wrap.children].forEach(b => { b.classList.toggle("on", b.dataset.value === value); b.ariaPressed = b.dataset.value === value })
  wrap.mark = mark; mark(start)
  return wrap
}

function setTab(name) {
  tab = name
  for (const s of ["download", "convert", "compress"]) $("#" + s).hidden = s !== name
  $$("nav button").forEach(b => { b.classList.toggle("on", b.dataset.tab === name); b.ariaCurrent = b.dataset.tab === name ? "page" : null })
  scrollTo(0, 0)
}

// --- download

async function look(url) {
  url = url.trim()
  const card = $("#linkcard"), mine = ++looking
  $("#link").value = url; $("#wipe").hidden = !url; link = null
  if (!url) return show(card)
  $("#link").blur()
  show(card, waitCard(/spotif/.test(url) ? "Finding it on YouTube..." : "Looking it up..."))
  const info = await call("look", { url })
  if (mine !== looking) return
  if (info.error) return show(card, el("p", { className: "bad", textContent: info.error }), button("retry", "Try again", () => look(url), "soft wide mt"))
  link = info
  let mode = info.audioOnly || about.settings.mode.startsWith("MP3") ? "Audio" : "Video", quality
  const hint = el("p", { className: "hint" }), spot = el("div")
  const fill = () => {
    const now = info.modes[mode]
    const pick = q => { quality = q; hint.textContent = now.all.find(a => a[0] === q)[1] }
    spot.replaceChildren(choose(now.all.map(a => [a[0], a[0]]), now.start, pick, "row"))
    pick(now.start)
  }
  fill()
  show(card,
    info.pic && el("img", { className: "shot", src: "pic/" + info.id, alt: "" }),
    el("div", { className: "chips" }, el("span", { className: "chip" }, el("img", { src: "site/" + info.site, alt: "" }), info.siteName), el("span", { className: "chip" }, info.kind)),
    el("div", { className: "name", textContent: info.title }), el("div", { className: "meta", textContent: info.meta }),
    !info.audioOnly && choose([["Video", "Video"], ["Audio", "Audio"]], mode, m => { mode = m; about.settings.mode = m === "Audio" ? "MP3 Audio" : "MP4 Video"; fill() }, "seg"),
    spot, hint,
    button("download", "Download", async e => {
      const b = e.currentTarget; b.disabled = true
      const r = await call("get", { id: info.id, mode, quality })
      b.disabled = false; toast(r.error || "Added")
    }, "go"),
    info.playlist && button("list", "Get the whole playlist", () => look(info.playlist), "soft wide mt"))
}

// --- convert and compress

async function pick(tool, list) {
  const files = [...list], card = $(`#${tool} .card`)
  if (!files.length) return
  const mine = picked[tool] = {}
  $(`#${tool} .pick`).classList.add("small")
  const paths = []
  for (const [n, f] of files.entries()) {
    show(card, waitCard(files.length > 1 ? `Opening ${n + 1} of ${files.length}...` : "Opening..."))
    let r
    try { r = await (await fetch("upload?name=" + encodeURIComponent(f.name), { method: "POST", body: f })).json() } catch { r = {} }
    if (picked[tool] !== mine) return
    if (r.path) paths.push(r.path)
  }
  const info = paths.length ? await call("check", { paths, tool }) : { error: "Couldn't open that file." }
  if (picked[tool] !== mine) return
  if (info.error) return show(card, el("p", { className: "bad", textContent: info.error }))
  picked[tool] = info
  const top = [
    info.pic && el("img", { className: "shot fit", src: "pic/" + info.ids[0], alt: "" }),
    el("div", { className: "chips" }, el("span", { className: "chip" }, info.kind)),
    el("div", { className: "name", textContent: info.title }),
    el("div", { className: "meta", textContent: info.meta + (info.skipped ? `  ·  ${info.skipped} skipped` : "") })]
  show(card, ...top, ...(tool === "convert" ? convertOptions(info) : compressOptions(info)))
}

function convertOptions(info) {
  let ext = info.formats[0]?.[0], all = false, found = null
  const wrap = el("div"), title = el("h3", { textContent: "Turn it into" })
  const go = button("sync", "", async () => toast((await call("convert", { ids: info.ids, ext })).error || "Added"), "go")
  const fill = () => {
    const list = found || (all ? info.formats : info.formats.slice(0, 8))
    if (found && !found.some(f => f[0] === ext) && found.length) ext = found[0][0]
    wrap.replaceChildren(list.length ? choose(list.map(f => [f[0], f[0].toUpperCase()]), ext, x => { ext = x; name() }, "row") : el("p", { className: "hint", textContent: "Nothing like that for this file" }))
    if (!found && !all && info.formats.length > 8) wrap.append(button("", `All ${info.formats.length} types`, () => { all = true; fill() }, "plain"))
    go.disabled = !list.length
    name()
  }
  const name = () => { go.lastChild.textContent = `Convert to ${(ext || "").toUpperCase()}` }
  go.append(" ")
  const find = el("input", { className: "find", type: "search", placeholder: "Search, like mp3 or word", oninput: async () => {
    const text = find.value.trim()
    const r = text ? await call("search", { ids: info.ids, text }) : null
    if (text !== find.value.trim()) return
    found = Array.isArray(r) ? r.map(x => info.formats.find(f => f[0] === x)) : null
    fill()
  } })
  fill()
  return [title, info.formats.length > 8 && find, wrap, go]
}

function compressOptions(info) {
  let method = info.start, percent = 50, level = 6, limit = null
  const size = el("span"), saved = el("b"), hint = el("p", { className: "hint" })
  const slider = el("input", { type: "range", oninput: () => { aims() ? (percent = +slider.value, limit = null, mb.value = "") : (level = +slider.value); plan() } })
  slider.ariaLabel = "How much smaller"
  const mb = el("input", { type: "text", inputMode: "decimal", oninput: () => {
    const n = parseFloat(mb.value.replace(",", "."))
    limit = !mb.value.trim() ? null : n >= .01 && n < 1e6 ? n * 1e6 : 0
    plan()
  } })
  mb.ariaLabel = "Size in MB"
  const under = el("div", { className: "under" }, "or fit under", mb, "MB")
  const aims = () => info.methods.find(m => m[0] === method)[3]
  const go = button("compress", "Compress", async () => toast((await call("compress", { ids: info.ids, method, percent, limit, level })).error || "Added"), "go")
  let turn = 0
  const plan = async () => {
    under.hidden = !aims()
    const mine = ++turn, r = await call("plan", { ids: info.ids, method, percent, limit, level })
    if (mine !== turn) return
    if (r.error) return void (hint.textContent = r.error)
    ;[slider.min, slider.max] = aims() ? [10, 95] : [1, 9]
    if (r.at != null) slider.value = r.at
    size.textContent = r.size; saved.textContent = r.saved; hint.textContent = r.note.charAt(0).toUpperCase() + r.note.slice(1)
    hint.classList.toggle("warn", r.careful); go.disabled = !r.ok
  }
  plan()
  return [el("div", { className: "sizes" }, size, saved), slider, under,
    choose(info.methods.map(m => [m[0], m[1]]), method, m => { method = m; plan() }, "row"), hint, go]
}

// --- the list

const nodes = new Map()
let busyNow = 0
function draw() {
  const count = rows.filter(r => ["queued", "running"].includes(r.state)).length
  if (count !== busyNow) native("busy", busyNow = count)
  $("#empty").hidden = rows.length > 0
  $("#clear").hidden = !rows.some(r => !["queued", "running"].includes(r.state))
  const list = $("#list"), alive = new Set(rows.map(r => r.id))
  for (const [id, n] of nodes) if (!alive.has(id)) { n.remove(); nodes.delete(id) }
  rows.forEach((r, i) => {
    let n = nodes.get(r.id)
    if (!n) {
      n = el("div", { className: "item" })
      const open = () => { const f = rows.find(x => x.id === r.id)?.files; if (f?.length === 1) native("open", f[0].path) }
      const pic = r.pic ? el("img", { className: "pic", src: "rowpic/" + r.id, alt: "" }) : el("div", { className: "pic" }, svg({ convert: "sync", compress: "compress" }[r.site] || "download"))
      n.text = el("div", { className: "s" }); n.acts = el("div", { className: "acts" }); n.fillbar = el("div"); n.line = el("div", { className: "line" }, n.fillbar)
      pic.onclick = open
      n.append(pic, el("div", { className: "mid", onclick: open }, el("div", { className: "t", textContent: r.title }), n.text), n.acts, n.line)
      nodes.set(r.id, n)
    }
    if (list.children[i] !== n) list.insertBefore(n, list.children[i] || null)
    const busy = r.state === "running" || r.state === "queued"
    n.text.textContent = (r.state === "done" ? [r.text, r.label, r.ago] : [r.label, r.text]).filter(Boolean).join(" · ")
    n.text.className = "s" + (r.state === "failed" ? " no" : "")
    n.line.hidden = !busy; n.fillbar.style.width = (r.frac || 0) * 100 + "%"
    if (n.state === r.state) return
    n.state = r.state
    const act = what => () => call("row", { id: r.id, do: what })
    n.acts.replaceChildren(...(busy ? [iconButton("close", "Cancel", act("cancel"))]
      : r.state === "done" ? [r.files?.length && iconButton("share", "Share", () => native("share", JSON.stringify(rows.find(x => x.id === r.id).files.map(f => f.path)))), iconButton("close", "Remove from the list", act("remove"))]
      : [iconButton("retry", "Try again", act("retry")), iconButton("close", "Remove from the list", act("remove"))]).filter(Boolean))
  })
}

// --- start

window.openLink = url => { setTab("download"); look(url) }  // shared from another app
window.goBack = () => { const d = $("#settings"); if (!d.open) return false; d.close(); return true }

async function begin() {
  about = await (await fetch("about")).json()
  lines = about.lines
  $$("[data-icon]").forEach(n => n.prepend(svg(n.dataset.icon)))
  $("#where").textContent = about.where; $("#ytdlp").textContent = "Version " + about.ytdlp; $("#version").textContent = "Grab " + about.app
  const mark = () => $$("#parallel button").forEach(b => b.classList.toggle("on", +b.textContent === about.settings.parallel))
  $$("#parallel button").forEach(b => b.onclick = () => { about.settings.parallel = +b.textContent; mark(); call("set", { name: "parallel", value: +b.textContent }) })
  mark()
  $$("nav button").forEach(b => b.onclick = () => setTab(b.dataset.tab))
  setTab("download")
  $("#linkform").onsubmit = e => { e.preventDefault(); look($("#link").value) }
  $("#link").oninput = () => { $("#wipe").hidden = !$("#link").value }
  $("#link").onpaste = () => setTimeout(() => look($("#link").value))
  $("#wipe").onclick = () => look("")
  $("#paste").onclick = async () => {
    let text = await native("paste")
    if (text == null) try { text = await navigator.clipboard.readText() } catch { }
    text ? look(text) : toast("Nothing copied")
  }
  for (const tool of ["convert", "compress"]) $(`#${tool} input`).onchange = e => { pick(tool, e.target.files).finally(() => e.target.value = "") }
  $("#clear").onclick = () => call("clear")
  $("#gear").onclick = () => $("#settings").showModal()
  $("#shut").onclick = () => $("#settings").close()
  $("#settings").onclick = e => { if (e.target === e.currentTarget) e.target.close() }
  $("#update").onclick = async e => {
    const b = e.currentTarget; b.disabled = true; $("#ytdlp").textContent = "Checking..."
    $("#ytdlp").textContent = (await call("update")).text || "Update failed"; b.disabled = false
  }
  listen()
  native("ready")
}
begin()
