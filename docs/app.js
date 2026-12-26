const form = document.querySelector("form"), log = document.querySelector("#log");
const count = document.querySelector("#count"), more = document.querySelector("#more");
const today = new Date().toLocaleDateString("en-CA");
const PAGE = 100, SITE = "https://rishimaaran.github.io/payerdiff/";
const CMS = "https://www.cms.gov/medicare-coverage-database/view/";
let changes, index, found = [], shown = 0;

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
  body.append(link, make("p", c.what, "what"), where);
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

// J0897 (billing) or C61 and M79.12 (diagnosis). CPT codes are only numbers and cannot be listed here.
const CODE = /^(?:[a-ce-z]\d{4}|[a-z]\d[0-9a-z](?:\.[0-9a-z]{1,4})?|\d{4}[0-9tufm])$/i;

/** Say where each billing code appears, and return the rules that hold any of them. */
function explain(codes) {
  const box = document.querySelector("#codes"), rules = new Set();
  box.replaceChildren();
  for (const code of codes) {
    if (/^\d/.test(code)) {
      const note = make("p", `${code} is a CPT code, which only its owner may list. The free `);
      const link = make("a", "command-line tool");
      link.href = "https://github.com/RishiMaaran/payerdiff#look-up-cpt-codes";
      note.append(link, " can look it up on your computer.");
      box.append(note);
    } else if (index.names[code]) {
      const holding = Object.keys(index.rules).filter((rule) => index.rules[rule].codes.includes(code));
      holding.forEach((rule) => rules.add(rule));
      const note = make("p", `${code}, ${index.names[code]}. In ${holding.length} ${holding.length === 1 ? "rule" : "rules"} now: `);
      holding.slice(0, 12).forEach((rule, n) => {
        const link = make("a", rule), kind = rule[0] === "A" ? "article" : "lcd";
        link.href = changes.find((c) => c.id === rule)?.url.replace(SITE, "") ?? `${CMS}${kind}.aspx?${kind}id=${rule.slice(1)}`;
        note.append(n ? ", " : "", link);
      });
      if (holding.length > 12) note.append(` and ${holding.length - 12} more`);
      box.append(note);
    }
  }
  return rules;
}

function filter() {
  const { state, show: kind, q } = Object.fromEntries(new FormData(form));
  const words = q.toLowerCase().split(/[\s,]+/).filter(Boolean);
  const codes = words.filter((word) => CODE.test(word)).map((word) => word.toUpperCase());
  const plain = words.filter((word) => !CODE.test(word));
  const named = explain(codes);
  found = changes.filter((c) => {
    if (state && c.kind !== "national" && !c.states.includes(state)) return false;
    if (kind === "soon" ? !later(c) : kind && kind !== "all" && c.kind !== kind) return false;
    if (kind !== "all" && kind !== "retired" && c.coverage === false) return false;
    if (codes.length && !codes.some((code) => c.codes.includes(code) || named.has(c.id))) return false;
    const text = `${c.title} ${c.contractor} ${c.id}`.toLowerCase();
    return plain.every((word) => text.includes(word));
  });
  const query = new URLSearchParams([...new FormData(form)].filter(([, value]) => value)).toString();
  history.replaceState(null, "", (query ? "?" + query : location.pathname) + location.hash);
  count.textContent = found.length ? `${found.length.toLocaleString("en-US")} ${found.length === 1 ? "change" : "changes"}` : "No changes match. Try fewer words, another state or every update.";
  log.replaceChildren();
  shown = 0;
  show();
}

for (const [name, value] of new URLSearchParams(location.search)) if (form.elements[name]) form.elements[name].value = value;
form.addEventListener("submit", (event) => event.preventDefault());
more.addEventListener("click", show);
const load = (path) => fetch(path).then((reply) => (reply.ok ? reply.json() : Promise.reject(reply.status)));
Promise.all([load("changes.json"), load("data/codes.json")]).then(([all, codes]) => {
  changes = all;
  index = codes;
  form.addEventListener("input", filter);
  filter();
}).catch(() => { count.textContent = "The full list did not load, so filters are off. Reload to try again."; });
