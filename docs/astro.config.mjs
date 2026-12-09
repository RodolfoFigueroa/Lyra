import { unified } from '@astrojs/markdown-remark';
import remarkApiLinks, { refreshApiLinks } from './scripts/remark-api-links.mjs';
import remarkMermaid from './scripts/remark-mermaid.mjs';
import starlight from '@astrojs/starlight';
import starlightPydocs, { pydocsSidebarGroup } from 'starlight-pydocs';
import { defineConfig } from 'astro/config';
import { copyFile, readdir, readFile } from 'node:fs/promises';
import { join } from 'node:path';
import { fileURLToPath } from 'node:url';

import navigation from './navigation.json' with { type: 'json' };

const docsBase = (process.env.LYRA_DOCS_BASE ?? '/Lyra/latest').replace(/\/$/, '');
const docsRef = process.env.LYRA_DOCS_REF ?? 'main';

function sidebarItem(item) {
  if (typeof item !== 'string') {
    return {
      label: item.label,
      collapsed: item.label !== 'Start here',
      items: item.items.map(sidebarItem),
    };
  }
  return item === 'api/lyra'
    ? { label: 'Python API', collapsed: true, items: [pydocsSidebarGroup] }
    : item === 'reference/generated'
    ? { autogenerate: { directory: item } }
    : item.replace(/\/index$/, '');
}

const sidebar = navigation.map(sidebarItem);

function ensureExpressiveCodeCssAsset() {
  return {
    name: 'ensure-expressive-code-css-asset',
    hooks: {
      'astro:build:done': async ({ dir, logger }) => {
        const distDir = fileURLToPath(dir);
        const astroDir = join(distDir, '_astro');
        let assetNames;

        try {
          assetNames = await readdir(astroDir);
        } catch {
          return;
        }

        const emittedCssAssets = assetNames.filter((name) => /^ec\.[\w-]+\.css$/.test(name));
        if (emittedCssAssets.length === 0) return;

        const htmlFiles = await findHtmlFiles(distDir);
        const referencedCssAssets = new Set();
        const ecCssReference = /\/_astro\/(ec\.[^"'<>\s]+\.css)/g;

        for (const file of htmlFiles) {
          const html = await readFile(file, 'utf8');
          for (const match of html.matchAll(ecCssReference)) {
            referencedCssAssets.add(match[1]);
          }
        }

        const existingAssets = new Set(assetNames);
        const sourceAsset = emittedCssAssets[0];

        for (const referencedAsset of referencedCssAssets) {
          if (existingAssets.has(referencedAsset)) continue;

          await copyFile(join(astroDir, sourceAsset), join(astroDir, referencedAsset));
          logger.info(`Copied ${sourceAsset} to ${referencedAsset}`);
        }
      },
    },
  };
}

async function findHtmlFiles(directory) {
  const entries = await readdir(directory, { withFileTypes: true });
  const files = await Promise.all(entries.map(async (entry) => {
    const fullPath = join(directory, entry.name);
    if (entry.isDirectory()) return findHtmlFiles(fullPath);
    return entry.isFile() && entry.name.endsWith('.html') ? [fullPath] : [];
  }));

  return files.flat();
}

export default defineConfig({
  site: 'https://rodolfofigueroa.github.io',
  base: docsBase,
  markdown: {
    processor: unified({
      remarkPlugins: [
        remarkMermaid,
        [remarkApiLinks, {
          root: fileURLToPath(new URL('./src/content/docs/', import.meta.url)), base: docsBase,
        }],
      ],
    }),
  },
  integrations: [
    refreshApiLinks(),
    starlight({
      title: 'Lyra',
      customCss: ['./src/styles/mermaid.css'],
      disable404Route: true,
      plugins: [starlightPydocs({
        runner: {
          command: ['uv', 'run', '--frozen', '--group', 'dev', 'python', '-m', 'griffe'],
        },
        packages: [{
          name: 'lyra',
          base: 'api/lyra',
          search: ['../src'],
          docstringStyle: 'google',
          filters: { imported: false },
          members: {
            include: [
              'lyra.sdk.**',
              'lyra.api.client.sync',
              'lyra.api.client.sync.**',
              'lyra.api.client.async_',
              'lyra.api.client.async_.**',
              'lyra.api.exceptions',
              'lyra.api.exceptions.**',
              'lyra.api.options',
              'lyra.api.options.**',
              'lyra.runtime.local',
              'lyra.runtime.local.**',
              'lyra.runtime.results',
              'lyra.runtime.results.**',
              'lyra.runtime.result_store',
              'lyra.runtime.result_store.**',
              'lyra.runtime.graph_errors',
              'lyra.runtime.graph_errors.**',
              'lyra.runtime.invocation',
              'lyra.runtime.invocation.**',
              'lyra.data.interventions',
              'lyra.data.interventions.**',
              'lyra.contracts.errors',
              'lyra.contracts.errors.**',
              'lyra.contracts.jobs',
              'lyra.contracts.jobs.**',
              'lyra.contracts.inspection',
              'lyra.contracts.inspection.**',
              'lyra.contracts.metric_scope',
              'lyra.contracts.metric_scope.**',
              'lyra.contracts.origins',
              'lyra.contracts.origins.**',
              'lyra.contracts.outputs',
              'lyra.contracts.outputs.**',
              'lyra.contracts.provider_scope',
              'lyra.contracts.provider_scope.**',
              'lyra.contracts.reports',
              'lyra.contracts.reports.**',
              'lyra.contracts.resources',
              'lyra.contracts.resources.**',
              'lyra.contracts.results',
              'lyra.contracts.results.**',
              'lyra.contracts.config',
              'lyra.contracts.config.**',
              'lyra.utils.date',
              'lyra.utils.date.**',
              'lyra.utils.ee',
              'lyra.utils.ee.**',
            ],
            exclude: [
              'lyra.sdk.dev',
              'lyra.sdk.diagrams',
              'lyra.sdk.handler',
              'lyra.sdk.interventions',
              'lyra.sdk.loading',
              'lyra.sdk.managed_provider',
              'lyra.sdk.output_schema',
              'lyra.sdk.plugin_cli',
              'lyra.sdk.provider_schema',
              'lyra.sdk.query_schema',
              'lyra.sdk.resource_lifecycle',
              'lyra.sdk.results',
              'lyra.sdk.storage_schema',
              'lyra.runtime.results.ResultStore',
            ],
          },
          extensions: ['griffe_pydantic'],
          sourceLink: {
            host: 'github',
            repo: 'RodolfoFigueroa/Lyra',
            ref: docsRef,
            root: '..',
          },
        }],
      })],
      expressiveCode: {
        defaultProps: {
          frame: 'code',
        },
      },
      description: 'Schema-driven spatial metric jobs and plugin execution.',
      editLink: {
        baseUrl: `https://github.com/RodolfoFigueroa/Lyra/edit/${docsRef}/docs/`,
      },
      social: [
        {
          icon: 'github',
          label: 'GitHub',
          href: 'https://github.com/RodolfoFigueroa/Lyra',
        },
      ],
      sidebar,
    }),
    ensureExpressiveCodeCssAsset(),
  ],
});
