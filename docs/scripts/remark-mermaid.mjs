import { fromHtml } from 'hast-util-from-html';
import { render } from 'pele';

export default function remarkMermaid() {
  return (tree) => {
    let count = 0;
    function walk(node) {
      if (!Array.isArray(node?.children)) return;
      node.children = node.children.map((child) => {
        if (child.type === 'code' && child.lang === 'mermaid') {
          const { svg } = render(child.value.trim(), { idPrefix: `mermaid-${++count}-` });
          const fragment = fromHtml(svg, { fragment: true });
          return {
            type: 'mermaidDiagram',
            data: {
              hName: 'figure',
              hProperties: { className: ['lyra-mermaid', 'not-content'] },
              hChildren: fragment.children,
            },
          };
        }
        walk(child);
        return child;
      });
    }
    walk(tree);
  };
}
