"use strict";
const STOP = new Set(["the","a","an","of","and","for","on","in","s","theorem","theorems","lemma"]);
const $ = id => document.getElementById(id);
const cache = new Map();
const get = url => {
  if (!cache.has(url)) cache.set(url, fetch(url).then(r => {
    if (!r.ok) throw new Error(url + " " + r.status);
    return r.json();
  }).catch(e => { cache.delete(url); throw e; }));
  return cache.get(url);
};
const fold = s => (s.normalize("NFKD").replace(/\p{M}/gu, "").toLowerCase().match(/[\p{L}\p{N}_]+/gu) || []).join(" ");
const split = s => s.replace(/([a-z0-9])([A-Z])/g, "$1 $2");
const tokens = s => [...new Set(fold(s).replace(/_/g, " ").split(" "))]
  .filter(t => t && !STOP.has(t) && (t.length > 1 || t > "\x7f"));
const shard = (word, n) => {
  let h = 0x811c9dc5;
  for (const b of new TextEncoder().encode(word)) h = Math.imul(h ^ b, 0x01000193) >>> 0;
  return h % n;
};
const plain = s => fold(s).replace(/\bs (?=\S)/g, "").replace(/^the /, "");
// How plainly a docstring states the theorem: 3 for "**Name.** ...", 2 for "**Name** in some form",
// 1 for "**Name (variant).**", 0 when the name does not open it.
function opensWith(title, doc) {
  const bold = doc.match(/^[^\p{L}\p{N}]*\*\*(.+?)\*\*/u), name = plain(title);
  if (!name) return 0;
  if (bold && plain(bold[1]) === name) return /^[^\p{L}\p{N}]*\*\*[^*]+?(?:[.:]\s*\*\*|\*\*\s*[.:])/u.test(doc) ? 3 : 2;
  const head = plain(bold ? bold[1] : doc.split(/[.:]\s/)[0].slice(0, 80)).replace(/^(a|an) /, "");
  if (/^(by|using|from|via|see|cf|in|of|for|and|with) /.test(head)) return 0;
  return (head + " ").startsWith(name + " ") || (head.replace(/^\S+ /, "") + " ").startsWith(name + " ") ? 1 : 0;
}
const SHOWN = 30;
// Edit distance, counting a swap of neighbours as one step; gives most + 1 when it is larger.
function near(a, b, most) {
  if (Math.abs(a.length - b.length) > most) return most + 1;
  let old2, old, row = Array.from({ length: b.length + 1 }, (_, i) => i);
  for (let i = 1; i <= a.length; i++) {
    old2 = old; old = row; row = [i];
    for (let j = 1; j <= b.length; j++) {
      let best = Math.min(old[j] + 1, row[j - 1] + 1, old[j - 1] + (a[i - 1] !== b[j - 1]));
      if (old2 && j > 1 && a[i - 1] === b[j - 2] && a[i - 2] === b[j - 1]) best = Math.min(best, old2[j - 2] + 1);
      row.push(best);
    }
    if (Math.min(...row) > most) return most + 1;
  }
  return row[b.length];
}
function correct(word, names) {
  const most = word.length < 4 ? 0 : word.length < 8 ? 1 : 2;
  // On a tie, swapped letters ("hanh" for "hahn") are likelier than a wrong one, then the commoner name wins.
  const letters = s => [...s].sort().join(""), mine = letters(word);
  let best = null;
  for (const [w, n] of Object.entries(names)) {
    const d = near(word, w, most);
    if (d > most) continue;
    const rank = d * 2 + (letters(w) !== mine);
    if (!best || rank < best[0] || (rank === best[0] && n > best[1])) best = [rank, n, w];
  }
  return best && best[2];
}
async function find(text, early) {
  const meta = await get("meta.json");
  let want = tokens(text), note = "";
  if (!want.length) return { meta, total: 0, hits: [] };
  const idsOf = async t => {
    const packed = (await get(`t/${shard(t, meta.shards)}.json`))[t] || [];
    let at = 0;
    return packed.map(d => (at += d));
  };
  // Entry numbers for a query: those with exactly this name first, then those with all of its words.
  const match = async (text, want) => {
    const [titled, ...lists] = await Promise.all([idsOf("=" + plain(text)), ...want.map(idsOf)]);
    lists.sort((a, b) => a.length - b.length);
    let ids = lists[0];
    for (const l of lists.slice(1)) { const s = new Set(l); ids = ids.filter(i => s.has(i)); }
    const first = titled.slice(0, 100), isFirst = new Set(first);
    return { first, ids: first.concat(ids.filter(i => !isFirst.has(i))) };
  };
  let { first, ids } = await match(text, want);
  if (!ids.length && split(text) !== text) {  // a Lean name such as mulEquiv, rather than a person's such as McMillan
    text = split(text); want = tokens(text);
    ({ first, ids } = await match(text, want));
  }
  // Gentlest repair first: a missing apostrophe ("mengers"), then words that match nothing, then unknown names.
  if (ids.length < 10) {
    const names = await get("names.json"), empty = async t => !(await idsOf(t)).length;
    const trim = async t => t.endsWith("s") && !(await empty(t.slice(0, -1))) ? t.slice(0, -1) : null;
    const repairs = [trim,
      async t => (await empty(t)) ? (await trim(t)) || correct(t, names) : null,
      async t => Object.hasOwn(names, t) ? null : (await trim(t)) || correct(t, names)];
    for (const repair of repairs) {
      // Someone else may have made the same slip, so a few matches do not prove that the spelling is right.
      if (repair !== trim && ids.length) break;
      const fixed = new Map();
      for (const t of want) { const fix = await repair(t); if (fix) fixed.set(t, fix); }
      if (!fixed.size) continue;
      const other = fold(text).split(" ").map(t => fixed.get(t) || t).join(" ");
      const found = await match(other, tokens(other));
      if (found.ids.length > 5 * ids.length) {
        text = other; want = tokens(other); ({ first, ids } = found);
        note = `Showing results for “${other}”. `;
        break;
      }
    }
  }
  const load = part => Promise.all(part.map(async i =>
    (await get(`e/${Math.floor(i / meta.block)}.json`))[i % meta.block]));
  const score = r => opensWith(text, r[1]) * 6 + (r[5] === "m" ? 0 : 1) + (r[1].includes("**") ? 1 : 0)
    + (want.every(t => tokens(split(r[0])).includes(t)) ? 3 : 0) - (r[6] ? 20 : 0);
  const rank = rows => ({ meta, note, total: ids.length, hits: rows.map((r, k) => [score(r), k, r])
    .sort((a, b) => b[0] - a[0] || a[1] - b[1]).slice(0, SHOWN).map(x => x[2]) });
  // Same-name results sit in one or two files, so show them while the others load.
  let rows = await load(first);
  if (rows.length >= SHOWN || ids.length === first.length) return rank(rows);
  if (rows.length) early({ ...rank(rows), more: true });
  rows = rows.concat(await load(ids.slice(first.length, first.length + 80)));
  return rank(rows);
}
const el = (tag, text, cls) => { const e = document.createElement(tag); e.textContent = text; if (cls) e.className = cls; return e; };
function show(meta, r) {
  const [repo, ref] = meta.repos[r[3]], li = el("li", "");
  const a = el("a", r[5] === "m" ? r[2] : r[0]);
  a.href = `https://github.com/${repo}/blob/${ref}/${r[2].split("/").map(encodeURIComponent).join("/")}#L${r[4]}`;
  li.append(a, el("p", r[1].replace(/\*\*/g, "").replace(/(^|\s)#+\s/g, "$1")));
  const where = el("div", repo + (r[5] === "m" ? ", file introduction" : ""), "where");
  if (r[6]) where.append(el("span", " (not proved here: uses sorry or an assumed axiom)", "sorry"));
  li.append(where);
  return li;
}
let turn = 0;
async function run(text) {
  const mine = ++turn;
  $("hits").replaceChildren();
  if (!text.trim()) { $("status").textContent = ""; return; }
  $("status").textContent = "Searching…";
  try {
    const draw = ({ meta, note = "", total, hits, more }) => {
      if (mine !== turn) return;
      $("status").textContent = total ? note + `${total.toLocaleString()} match${total === 1 ? "" : "es"}` + (more ? ", loading more…" : total > hits.length ? `, showing ${hits.length}` : "")
        : "No match in this index. Try fewer words, or another name for the theorem.";
      $("hits").replaceChildren(...hits.map(r => show(meta, r)));
    };
    draw(await find(text, draw));
  } catch (e) {
    if (mine === turn) $("status").textContent = "The search data could not be loaded. Check your connection and try again.";
  }
}
$("form").addEventListener("submit", e => {
  e.preventDefault();
  const q = $("q").value;
  history.pushState(null, "", q ? "?q=" + encodeURIComponent(q) : location.pathname);
  run(q);
});
const load = () => { const q = new URLSearchParams(location.search).get("q") || ""; $("q").value = q; run(q); };
addEventListener("popstate", load);
load();
get("meta.json").then(m => { $("about").textContent =
  `${m.entries.toLocaleString()} named results and file introductions from ${m.repos.length.toLocaleString()} projects. Index built ${m.built}.`; }).catch(() => {});
