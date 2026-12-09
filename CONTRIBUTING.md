# Contributing to Lyra

Contributor guides live in the `Contribute` section of the documentation:

- [Set up and verify changes](docs/src/content/docs/contribute/development.mdx): repository map, local uv and `lyra-plugin dev` setup, required checks, testing standards, and change discipline
- [Write and validate documentation](docs/src/content/docs/contribute/documentation.md): Starlight site builds, generated references, authoring rules, automatic API links, and GitHub Pages publishing
- [Run and compare performance benchmarks](docs/src/content/docs/contribute/benchmarks.mdx): local Airspeed Velocity (ASV) runs, commit comparisons, and CI report inspection

## Publish a Lyra release

Release Please opens a release pull request for changes on `main`. Review the proposed version and its entry in the root `CHANGELOG.md`. The release-lock workflow updates the root and example lockfiles; check that they resolve Lyra at the proposed version.

Example plugins have their own distribution names and release versions.

Leave the pull request open to include more changes. When the required checks pass and you’re ready to publish, merge the pull request. Wait for publication to finish before merging another release pull request.

CI builds and smoke-tests the Python distribution at the merge commit. After the Python and documentation checks pass, the publisher pushes the container image with the version and `latest` tags. It then tags the same commit as `vX.Y.Z` and publishes the GitHub Release using the root changelog entry. The attached `release-manifest.json` records the version, tag, and merge commit.

The repository secret `RELEASE_PLEASE_TOKEN` must be able to update release pull requests, push tags, create releases, and edit pull request labels. GitHub’s package token publishes the container image. To install the Python distribution from a release, follow [Install Lyra for Python](docs/src/content/docs/start/installation.md).

Use `fix` for patch changes, `feat` for minor changes, and `!` or a `BREAKING CHANGE` footer for breaking changes. Below `1.0`, breaking changes advance the minor version.

### Retry a failed release

In GitHub Actions, open the failed publication run and rerun the failed jobs. The publisher stops if the release tag points to a different commit. A retry can finish a draft release. If the release is already public, the publisher skips the image push and verifies the attached manifest.

If Release Please reports `There are untagged, merged release PRs outstanding`, find the merged pull request labeled `autorelease: pending`. Check its publication run for failed jobs. After publication succeeds, the publisher replaces the pending label with `autorelease: tagged`.
