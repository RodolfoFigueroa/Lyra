---
title: Write and validate documentation
description: Build and check the Starlight documentation site, keep generated references synced with source contracts, use CodeExample and automatic API links, and understand GitHub Pages publishing.
contentType: How-to
sidebar: { label: "Write and validate documentation" }
---

Update the public documentation in `docs/` whenever you change behavior it describes. Build and validate the Astro Starlight site, follow Lyra’s page conventions, update generated references, and see how GitHub Pages publishes versioned builds.

## Build and validate the site

Install the documentation site’s Node dependencies and run the complete validation pipeline from the repository root:

```sh
uv run python -m pytest -n auto --import-mode=importlib docs/tests
npm ci --prefix docs
npm run ci --prefix docs
```

`npm run ci --prefix docs` runs Remark plugin unit tests, regenerates source-derived references and portable LLM exports, builds the Starlight site, type-checks Astro files, and checks every local link and Python API anchor.

## Organize authored guides

Keep the seven documentation areas focused on starting, running metrics, building plugins, operating deployments, understanding concepts, looking up contracts, and contributing to Lyra. The [city tutorial](../../plugins/tutorial/) owns the progressive learning path, while task guides stay independently usable.

Maintain named examples and expected values in `examples/city-plugin/`, and keep service clients isolated in every documentation test. Follow these authoring rules on every page:

- **Frontmatter**: declare `title`, `description`, `contentType`, and a sentence-case `sidebar.label` matching `title`
- **Navigation parity**: register every authored `.md` or `.mdx` page in `docs/navigation.json`, which drives both the sidebar and the portable `llms.txt` and `llms-full.txt` exports
- **Split Python examples**: when splitting a runnable Python example across multiple snippets, give every piece the same filename `title` and update `docs/tests/test_docs_contract.py` to execute them in order; pass `title` to `<CodeExample>` for source-backed snippets

## Update generated reference contracts

Edit the owning source code instead of modifying generated Markdown or JSON artifacts by hand. `docs/scripts/generate_docs.py` rebuilds generated reference pages under `docs/src/content/docs/reference/generated/` and generated contracts under `docs/public/`, and Git ignores those outputs.

To change generated reference output, update the source Pydantic models, docstrings, configuration field metadata, FastAPI routes, argparse parsers, or Model Context Protocol (MCP) tool contracts. Rerun `npm run ci --prefix docs` to verify the regenerated pages and machine-readable exports.

## Link to the Python API automatically

Backticked Python names in documentation prose link to their generated API headings automatically when the name identifies one unique destination. Qualified paths (such as `lyra.sdk.LocationProvider` or `LocalRunner.run`) and unique public PascalCase class names autolink, including empty call parentheses; bare lowercase tokens never autolink.

Headings and fenced code blocks don’t receive automatic links. Use a qualified name or an explicit Markdown link to resolve an ambiguous symbol, and wrap a name in a raw `<code>` element to keep it unlinked.

## Understand GitHub Pages publishing

GitHub Pages publishes changes on `main` at `/Lyra/latest/` and stable releases at `/Lyra/versions/X.Y.Z/`. The site root opens `/Lyra/latest/` until Lyra publishes its first stable `vX.Y.Z` release, and opens the highest published stable version afterward.

Pushes to `main` and successful releases trigger the GitHub Pages workflow, and you can also start it manually from GitHub Actions. The workflow reuses the validated Latest build when it matches the current `main` commit and builds release documentation from the commit the release tag points to. Before deploying, it rechecks the `main` commit, release tag, and release commit, skipping deployment if any of them changed during the build.
