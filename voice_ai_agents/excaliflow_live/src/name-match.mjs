// Finds which boxes someone named in a sentence, so those boxes can light up.

const BOXES = new Set(['rectangle', 'ellipse', 'diamond', 'sticky', 'text']);
// Too common in speech to mean a box, even if a box is called that.
const EVERYDAY = new Set(['a', 'an', 'and', 'all', 'at', 'be', 'box', 'by', 'do', 'for', 'from', 'i', 'in', 'is', 'it', 'me', 'my', 'no', 'not', 'of', 'on', 'or', 'so', 'that', 'the', 'this', 'to', 'up', 'we', 'yes', 'you']);

const words = s => String(s || '').normalize('NFKC').toLowerCase().match(/[\p{L}\p{N}]+/gu) || [];

/** Ids of the boxes named in `sentence`, in the order they were said. */
export function matchNames(sentence, elements) {
  const said = words(sentence);
  if (said.length === 0) return [];
  const byName = new Map();
  let longest = 0;
  for (const e of elements) {
    if (!e || !BOXES.has(e.type)) continue;
    const label = words(String(e.text || '').split('\n')[0]);
    const name = label.join('');
    if (!name || (label.length === 1 && EVERYDAY.has(name))) continue;
    if (!byName.has(name)) byName.set(name, []);
    byName.get(name).push(e.id);
    longest = Math.max(longest, name.length);
  }
  const ids = [];
  for (let i = 0; i < said.length; ) {
    // Longest name first, spaces ignored: "vector d b" is Vector DB, "data base" is Database.
    let best = null;
    let run = '';
    for (let j = i; j < said.length && run.length <= longest; j++) {
      run += said[j];
      const name = byName.has(run) ? run : byName.has(run.replace(/s$/, '')) ? run.replace(/s$/, '') : null;
      if (name) best = { name, next: j + 1 };
    }
    if (best) ids.push(...byName.get(best.name));
    i = best ? best.next : i + 1;
  }
  return [...new Set(ids)];
}
