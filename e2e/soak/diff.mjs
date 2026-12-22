// lo.heapsnapshot hi.heapsnapshot: what hi has more of, by type and name, and who holds it.
import { readFileSync } from "node:fs";
function load(p) {
  const s = JSON.parse(readFileSync(p, "utf8"));
  const m = s.snapshot.meta, nf = m.node_fields.length, ef = m.edge_fields.length;
  const N = s.nodes, E = s.edges, S = s.strings, types = m.node_types[0], et = m.edge_types[0];
  const at = (f) => m.node_fields.indexOf(f), ea = (f) => m.edge_fields.indexOf(f);
  const n = N.length / nf, by = new Map();
  const start = new Uint32Array(n + 1);
  for (let i = 0, e = 0; i < n; i++) { start[i] = e; e += N[i * nf + at("edge_count")]; start[i + 1] = e; }
  const name = (i) => `${types[N[i * nf + at("type")]]}:${S[N[i * nf + at("name")]].slice(0, 60).replace(/\n/g, " ")}`;
  const size = (i) => N[i * nf + at("self_size")];
  const id = (i) => N[i * nf + at("id")];
  let total = 0;
  for (let i = 0; i < n; i++) { const k = types[N[i * nf + at("type")]] === "string" ? "string:*" : name(i); const b = by.get(k) ?? [0, 0]; b[0] += size(i); b[1]++; by.set(k, b); total += size(i); }
  const parents = () => {
    const from = new Int32Array(n).fill(-1), via = new Array(n), d = new Int32Array(n).fill(-1);
    const q = [0]; d[0] = 0;
    for (let h = 0; h < q.length; h++) { const i = q[h];
      for (let e = start[i]; e < start[i + 1]; e++) {
        const t = et[E[e * ef + ea("type")]]; if (t === "weak") continue;
        const to = E[e * ef + ea("to_node")] / nf; if (d[to] >= 0) continue;
        d[to] = d[i] + 1; from[to] = i; const no = E[e * ef + ea("name_or_index")]; via[to] = `${t[0]}.${t === "element" || t === "hidden" ? no : S[no]}`; q.push(to);
      } }
    return { from, via };
  };
  return { n, by, total, name, size, id, parents, sum: s.snapshot };
}
const [lo, hi] = process.argv.slice(2, 4).map(load);
console.log(`lo ${(lo.total / 1048576).toFixed(1)} MB in ${lo.n} objects, hi ${(hi.total / 1048576).toFixed(1)} MB in ${hi.n}`);
const rows = [];
for (const k of new Set([...lo.by.keys(), ...hi.by.keys()])) { const a = lo.by.get(k) ?? [0, 0], b = hi.by.get(k) ?? [0, 0]; rows.push([k, b[0] - a[0], b[1] - a[1]]); }
rows.sort((a, b) => Math.abs(b[1]) - Math.abs(a[1]));
for (const [k, d, c] of rows.slice(0, 30)) console.log(`DIFF ${(d / 1024).toFixed(0).padStart(7)} kB ${String(c).padStart(7)} ${k}`);
const old = new Set(); for (let i = 0; i < lo.n; i++) old.add(lo.id(i));
const { from, via } = hi.parents();
const chains = new Map();
for (let i = 0; i < hi.n; i++) if (!old.has(hi.id(i))) {
  const path = []; for (let j = i; j >= 0 && path.length < 60; j = from[j]) path.push(`${via[j] ?? ""}>${hi.name(j).slice(0, 40)}`);
  // The last new object on the way to the root: what holds all of this.
  let j = i, top = i; for (let c = 0; j > 0 && c < 400; j = from[j], c++) if (!old.has(hi.id(j))) top = j;
  const p = []; for (let x = top, c = 0; x >= 0 && c < 9; x = from[x], c++) p.push(`${hi.name(x).slice(0, 45)}[${(via[x] ?? "").slice(0, 40)}]`);
  const key = p.join(" < "); const b = chains.get(key) ?? [0, 0]; b[0] += hi.size(i); b[1]++; chains.set(key, b);
}
for (const [k, [b, c]] of [...chains].sort((a, b) => b[1][0] - a[1][0]).slice(0, 14)) console.log(`HELD ${(b / 1024).toFixed(0)} kB ${c} new objects by ${k}`);
