// Generic XML -> JSON for display. Attributes become "@NAME" keys, repeated child
// tags become arrays, and an element with only text becomes that string.
function convert(el: Element): unknown {
  const out: Record<string, unknown> = {};
  for (const a of Array.from(el.attributes)) out[`@${a.name}`] = a.value;

  for (const child of Array.from(el.children)) {
    const value = convert(child);
    const prev = out[child.tagName];
    if (prev === undefined) out[child.tagName] = value;
    else if (Array.isArray(prev)) prev.push(value);
    else out[child.tagName] = [prev, value];
  }

  const text = el.children.length ? '' : (el.textContent ?? '').trim();
  if (!Object.keys(out).length) return text;
  if (text) out['#text'] = text;
  return out;
}

export function xmlToJson(xml: string): string {
  const doc = new DOMParser().parseFromString(xml, 'application/xml');
  if (doc.querySelector('parsererror')) throw new Error('Could not parse the XML.');
  const root = doc.documentElement;
  return JSON.stringify({ [root.tagName]: convert(root) }, null, 2);
}
