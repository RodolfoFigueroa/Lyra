import assert from 'node:assert/strict';
import test from 'node:test';
import { createMarkdownProcessor } from '@astrojs/markdown-remark';
import { toEstree } from 'hast-util-to-estree';
import remarkParse from 'remark-parse';
import remarkRehype from 'remark-rehype';
import { unified } from 'unified';
import remarkMermaid from './remark-mermaid.mjs';

test('renders mermaid fenced blocks into inline themeable SVG figures', async () => {
  const processor = await createMarkdownProcessor({ remarkPlugins: [remarkMermaid] });
  const md = [
    '```mermaid',
    'flowchart LR',
    '  A[Selected blocks] --> B[streets_for_blocks]',
    '  A --> C[block_maintenance]',
    '```',
    '',
    '```python',
    'x = 1',
    '```',
    '',
    '```mermaid',
    'flowchart TD',
    '  X[Client] --> Y[API]',
    '```',
  ].join('\n');

  const result = await processor.render(md);
  assert.equal((result.code.match(/<figure class="lyra-mermaid not-content">/g) ?? []).length, 2);
  assert.equal((result.code.match(/<svg\b/g) ?? []).length, 2);
  assert.match(result.code, /Selected blocks/);
  assert.match(result.code, /Client/);
  assert.match(result.code, /API/);
  assert.doesNotMatch(result.code, /data-language="mermaid"/);
  assert.match(result.code, /x.*1/);
});

test('rendered mermaid HAST converts cleanly for MDX compilation', async () => {
  const pipeline = unified().use(remarkParse).use(remarkMermaid).use(remarkRehype);
  const mdast = pipeline.parse('```mermaid\nflowchart LR\n  A[One] --> B[Two]\n```');
  const hast = await pipeline.run(mdast);
  assert.equal(hast.children[0].tagName, 'figure');
  const estree = toEstree(hast);
  assert.equal(estree.type, 'Program');
});

test('rejects invalid mermaid syntax at build time', async () => {
  const processor = await createMarkdownProcessor({ remarkPlugins: [remarkMermaid] });
  await assert.rejects(() => processor.render('```mermaid\nnot a valid diagram type\n```'));
});
