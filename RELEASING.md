# Releasing

## Method

CI, with [release-please](https://github.com/googleapis/release-please). It keeps one open release PR per component that has unreleased changes. Merging that PR is the release: `.github/workflows/release.yml` then creates the tag and GitHub Release and, for `dual-models`, publishes to npm.

No tests gate a release. The repo has no test workflow, and the release workflow runs none.

## Components

| Name | Path | Files carrying the version | Changelog | Tag format |
|---|---|---|---|---|
| `harness6` | `plugins/harness6` | `.claude-plugin/plugin.json`, `.codex-plugin/plugin.json`, `hooks/validate.py`, and the `harness6` entry in the root `.claude-plugin/marketplace.json` | `plugins/harness6/CHANGELOG.md` | `harness6-vX.Y.Z` |
| `auto-review` | `plugins/auto-review` | `.codex-plugin/plugin.json` | `plugins/auto-review/CHANGELOG.md` | `auto-review-vX.Y.Z` |
| `dual-models` | `extensions/dual-models` | `package.json`, `package-lock.json` | `extensions/dual-models/CHANGELOG.md`, created by its first release PR | `dual-models-vX.Y.Z` |

`.release-please-manifest.json` also records every version. release-please updates all of these files; never edit them by hand.

## Version rule

release-please reads the commits on `main` that touch a component's path.

| Commit | Below 1.0 | From 1.0 |
|---|---|---|
| `fix:` | patch | patch |
| `feat:` | patch | minor |
| breaking (`feat!:`, `fix!:` or a `BREAKING CHANGE:` footer) | minor | major |
| `chore:`, `docs:`, `ci:`, `refactor:`, `test:` | no release | no release |

Use `fix:` or `feat:` for anything users should receive, including infrastructure upgrades.

A release includes every component with an open release PR, or only the one named. Each has its own PR and version.

### Choosing the version yourself

To force a version, or to release a component that has only `chore:`-type commits, edit the description of a PR that is already merged:

1. Pick a PR squash-merged since the component's last tag that touched **only that component's path**. If it touched several components, the version applies to all of them. If there is no such PR, halt.
2. Keep its description and append this block. The first line is the PR's original commit title; `Release-As` takes a full version, so turn `minor` into a number first.

   ```
   BEGIN_COMMIT_OVERRIDE
   feat(harness6): original commit title

   Release-As: 0.5.0
   END_COMMIT_OVERRIDE
   ```

   ```sh
   gh pr view <number> --json body -q .body > body.md   # append the block to body.md
   gh pr edit <number> --body-file body.md
   ```

3. Run the workflow with `gh workflow run release.yml` and wait for it to finish. The component's release PR now has that version.

## Steps

**First release only: tag the versions that predate this method.** Skip any tag that `git ls-remote --tags origin` already lists. Nothing is published to npm, because `dual-models` 0.0.3 is already there.

```sh
gh release create harness6-v0.4.5 --target 560d738158eb10658adb38392892436ba1815870 --title "harness6: v0.4.5" --notes "Baseline for release-please."
gh release create auto-review-v0.3.1 --target 216a50d35ddff79d425d3bf1040ff00da75a11e8 --title "auto-review: v0.3.1" --notes "Baseline for release-please."
gh release create dual-models-v0.0.3 --target 6a3801eb2dd1d1e78cff4f2afc1abf77e994352b --title "dual-models: v0.0.3" --notes "Baseline for release-please."
```

**Every release:**

1. Make sure no release run is in progress: `gh run list --workflow release.yml --limit 3`.
2. List the pending releases. If there are none, there is nothing to release.

   ```sh
   gh pr list --label "autorelease: pending" --json number,title
   ```

3. Merge one release PR: `gh pr merge <number> --squash`.
4. Wait for the workflow run that the merge started: `gh run watch <run-id> --exit-status`. CI creates the tag and GitHub Release, publishes `dual-models` if it was released, and refreshes the remaining release PRs.
5. Verify the version (below), then repeat from step 3 for the next PR. Merge them one at a time: they all edit `.release-please-manifest.json`, so the others conflict until CI refreshes them.

**If a run fails**, re-run it with `gh run rerun <run-id> --failed`. Any later run also finishes the job: release-please tags merged release PRs still labelled `autorelease: pending`, and the npm job publishes the current `dual-models` version if it is tagged but not on npm.

## Verify

```sh
gh release view <component>-v<version>
```

- `harness6` and `auto-review` install straight from this repo's `main`, so they are available once the release PR is merged.
- `dual-models` must also be on npm: `npm view @dzungtr/dual-models@<version> version`.

## Prerequisites

- An authenticated `gh` with write access to this repo.
- **Repo setting, once:** Settings > Actions > General > "Allow GitHub Actions to create and approve pull requests". Without it, release-please cannot open release PRs.
- **npm trusted publisher, once:** in the settings of `@dzungtr/dual-models` on npmjs.com, add a GitHub Actions publisher with organization `dzungtr`, repository `harness6`, workflow filename `release.yml` and no environment, and allow `npm publish`. No npm token is stored.
