// Parses every ```mermaid block in the Markdown files given as arguments.
// Prints one line per failure (file:line: message); exits 1 if any block fails.
import fs from 'node:fs';
import { JSDOM } from 'jsdom';

const dom = new JSDOM('<!doctype html><body></body>');
globalThis.window = dom.window;
globalThis.document = dom.window.document;
const { default: mermaid } = await import('mermaid/dist/mermaid.core.mjs');

let blocks = 0;
let failed = 0;
for (const file of process.argv.slice(2)) {
  const text = fs.readFileSync(file, 'utf8');
  for (const m of text.matchAll(/^```mermaid\n([\s\S]*?)^```/gm)) {
    blocks++;
    try {
      await mermaid.parse(m[1]);
    } catch (e) {
      failed++;
      const line = text.slice(0, m.index).split('\n').length;
      console.log(`${file}:${line}: Mermaid: ${String(e.message).split('\n')[0]}`);
    }
  }
}
console.log(`mermaid: ${blocks} diagrams, ${failed} failed`);
process.exit(failed ? 1 : 0);
