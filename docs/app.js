const form = document.querySelector("form"), log = document.querySelector("#log");
const count = document.querySelector("#count"), more = document.querySelector("#more");
const today = new Date().toLocaleDateString("en-CA");
const PAGE = 100, SITE = "https://rishimaaran.github.io/payerdiff/";
let changes, found = [], shown = 0;

const make = (tag, text, name) => Object.assign(document.createElement(tag), { textContent: text ?? "", className: name ?? "" });
const nice = (day, year = true) =>
  new Date(day + "T12:00").toLocaleDateString("en-US", { month: "short", day: "numeric", ...(year && { year: "numeric" }) });
const later = (c) => c.effective > today && c.kind !== "retired" && c.kind !== "proposed";

function status(c) {
  if (c.kind === "retired") return c.retired ? "Retired " + nice(c.retired) : "Retired";
  if (c.kind === "proposed") return c.comments_until >= today ? "Comments open until " + nice(c.comments_until) : "Proposed";
  if (!c.effective) return "";
  return (later(c) ? "Starts " : "In effect since ") + nice(c.effective);
}

function place(c) {
  if (c.kind === "national") return "Nationwide";
  return c.states.length <= 3 ? c.states.join(", ") : c.states.length + " states and territories";
}

function row(c) {
  const item = make("li"), time = make("time", nice(c.posted, false)), body = make("div"), link = make("a", c.title);
  time.dateTime = c.posted;
  link.href = c.url.replace(SITE, "");
  const where = make("p", place(c));
  where.title = c.states.join(", ");
  where.append(make("span", c.id));
  body.append(link, where);
  item.append(time, body, make("p", status(c), later(c) ? "when soon" : "when"));
  return item;
}

function show() {
  const part = document.createDocumentFragment();
  for (const c of found.slice(shown, shown + PAGE)) {
    const before = found[shown - 1]?.posted.slice(0, 4) ?? today.slice(0, 4);
    if (c.posted.slice(0, 4) !== before) part.append(make("li", c.posted.slice(0, 4), "year"));
    part.append(row(c));
    shown++;
  }
  log.append(part);
  more.hidden = shown >= found.length;
}

function filter() {
  const { state, show: kind, q } = Object.fromEntries(new FormData(form));
  const words = q.toLowerCase().split(/\s+/).filter(Boolean);
  found = changes.filter((c) => {
    if (state && c.kind !== "national" && !c.states.includes(state)) return false;
    if (kind === "soon" ? !later(c) : kind && c.kind !== kind) return false;
    const text = `${c.title} ${c.contractor} ${c.id}`.toLowerCase();
    return words.every((word) => text.includes(word));
  });
  const query = new URLSearchParams([...new FormData(form)].filter(([, value]) => value)).toString();
  history.replaceState(null, "", (query ? "?" + query : location.pathname) + location.hash);
  count.textContent = found.length ? `${found.length.toLocaleString("en-US")} ${found.length === 1 ? "change" : "changes"}` : "No changes match. Try fewer words or another state.";
  log.replaceChildren();
  shown = 0;
  show();
}

for (const [name, value] of new URLSearchParams(location.search)) if (form.elements[name]) form.elements[name].value = value;
form.addEventListener("submit", (event) => event.preventDefault());
more.addEventListener("click", show);
fetch("changes.json").then((reply) => (reply.ok ? reply.json() : Promise.reject(reply.status))).then((all) => {
  changes = all;
  form.addEventListener("input", filter);
  filter();
}).catch(() => { count.textContent = "The full list did not load, so filters are off. Reload to try again."; });
