---
name: release
description: Publish a new version of a component using the repository's own release method, finishing only once consumers can install or pull it; a repo with no method gets one set up instead. Invoke explicitly with /release (Claude Code) or $release (Codex), optionally with a component and a version or major|minor|patch.
disable-model-invocation: true
---

# release — publish a version with the repo's own method

Usage: `release [component] [version | major | minor | patch]`

A **release** publishes a version so consumers can install or pull it. It is not a deployment: skip any deploy steps the repo documents alongside.

The repo's release method is the authority. Find it and run it; add no rules of your own beyond the defaults below, which apply only where the method is silent.

Typing the command is the approval, and the only human check before publishing. For that reason only the user starts this skill; never call it from another skill or on your own judgment.

## Rules for every run

- **No approval stops.** Run to the end, including merging this release's own PR. That permission covers no other PR.
- **Halt** on failing CI, a required review, merge conflicts, a version that contradicts the tooling, or an argument that names nothing in the repo. Pending checks are not a failure: wait for them.
- **Never** bypass branch protection or use an admin merge.
- **Never** move or delete a tag.
- **Never** edit or switch branches in the main workspace. Make changes and run local release commands in a worktree under `.worktrees/`, created from the freshly fetched default branch or from the release commit. Remove the worktrees you created once the release is verified.
- Name credentials when one is missing; never print or commit their values.

Requires a git repository, and an authenticated `gh` wherever the method uses GitHub.

End every run with exactly one of: versions verified as available; set-up PR open; nothing to release; or halted, stating what is done, what is missing and why.

## 1. Detect the method

Fetch first (`git fetch origin --tags`), then read the **remote default branch**, not the working tree, which may be stale or on another branch. A method is any of:

- release tooling config (changesets, release-please, semantic-release, goreleaser and similar)
- a CI workflow that publishes or releases
- a release script or make target
- `RELEASING.md`, or a release section in `CLAUDE.md`, `AGENTS.md`, `README.md` or `CONTRIBUTING.md`

An unwritten habit, such as a history of version-bump commits or hand-made tags, is **not** a method. It may inform set-up's recommendations.

- `RELEASING.md` present: it wins over everything else.
- No `RELEASING.md`, sources agree or complement each other (config plus the workflow that runs it): that is the method.
- No `RELEASING.md`, sources conflict: halt and list them.
- Nothing: go to **Set up**.

## 2. Work out where the release stands

Read-only, from remote state only (no local state file), so a run that failed halfway is resumed by the next one.

The **current version** is the one in the component's version files on the default branch, or, where the method keeps no version in files, the latest release tag. For each component, check in order, skipping steps the method does not use:

1. **Bump merged**: the commit that set the current version is on the default branch.
2. **Tag**: `git ls-remote --tags origin`.
3. **GitHub Release**: `gh release view <tag>`.
4. **Artifact available**: the method's verify command, or a query of wherever its publish step pushes (registry version, image tag, release asset). If the method publishes nowhere else, the merge to the default branch is the publication. If you cannot tell how to verify, halt and say so.

**A step is missing:** finish this same version, starting at the first missing step. Do not skip ahead to a new number. See **When publishing fails**.

- Build, tag and publish from the commit that set the version (or the existing tag), never from a later commit under an old number.
- If the argument names a different version, halt and show both.
- When it is done, report any newer unreleased changes; they are the next run's work.

Where the tooling records what is pending (registry comparison, release PR labels), its record overrides these checks.

**Nothing is missing:** an already open release or bump PR is the next release; continue with it rather than opening another. Otherwise look for changes since the last release, meaning commits under the component's path since its last tag, or, with no tag, since the last commit that changed its version. Tooling that tracks pending changes itself (changeset files) is the better answer. If nothing is pending, say so and exit.

**Components.** The tooling picks which are released; without tooling, `RELEASING.md` states the rule. Release only changed ones. A component argument narrows the run; if the method cannot release it alone, halt and say why.

## 3. Release

**Version**, first that applies:

1. The version the tooling computes. If the argument contradicts it, halt and show both.
2. The user's argument.
3. A patch bump.

Do not derive a bump from commit messages or the diff yourself.

Follow the method's steps in order, with its commands as written in the repo (scripts, make targets, workflow inputs, pinned tool version). Where CI runs a step, trigger or watch CI; do not repeat the step locally. Consult the tool's current docs for anything the repo leaves unstated.

**Bump PR.** Create it from a worktree if the method has one and none is open. Before merging, confirm it contains only this release's changes (versions, changelogs, consumed release notes). Merge it the way the repo usually merges, once checks pass. If the method instead commits straight to the default branch and the push is rejected, halt.

Common tooling:

- **changesets**: the pending `.changeset/*.md` files determine versions and packages. No pending changesets and nothing unpublished means nothing to release, even if there are commits; say which commits lack one. The version step (`changeset version`) is usually delivered by CI as a release PR (by default titled `Version Packages`, on branch `changeset-release/<base>`); merging it lets CI publish. `changeset publish` publishes every package version not yet on the registry and creates tags locally, so without CI run it on the version commit and push the tags.
- **release-please**: it keeps a release PR open; merging that PR is the release decision. CI then tags and creates the GitHub Release, and moves the PR label from `autorelease: pending` to `autorelease: tagged`. Publishing artifacts is a separate workflow step: verify it too. A manifest version with no tag is unfinished only if its merged release PR is still labelled `autorelease: pending`.

**Verify.** Do not report success until every released version passes step 4 above. A registry may lag a successful publish; retry for a few minutes.

## When publishing fails

Re-run a failed publish job once (`gh run rerun <run-id> --failed`), or the failed local command once. If it fails again, stop and report the log. Rolling back is not an option: someone may already have pulled what was published.

If the fix needs a change to the code or workflow, that version cannot be completed: say it is abandoned and leave its tag and release in place. On a later run, if that version's logs show such a failure and the fix has merged since its commit, treat it as abandoned and release the next version past it.

## Set up (no method found)

If an open PR already adds `RELEASING.md`, report it and stop.

1. **Look up facts** before asking anything: languages and package managers, components and every file carrying each version (note any that disagree), changelogs, existing tags and releases, CI, where artifacts could be published.
2. **Interview the user.** Ask only for decisions, one question at a time, each with your recommendation and its reason.
   - First: should releases be manual, or run by CI?
   - Then whatever the stack leaves unclear, such as: publish target, tooling or none, which version is right where files disagree, how the next version is chosen, which components a run includes (always ask when there are several), tag format, changelog, how to verify, names of credentials needed.
3. **Check current docs** before naming any action, registry, tool or version in a workflow or command.
4. In a worktree, write `RELEASING.md` from [references/releasing-template.md](references/releasing-template.md), plus any workflow or tool config the choices require. Add a one-line pointer to it in whichever of `CLAUDE.md` and `AGENTS.md` exist; if neither does, ask which to create.
5. Open a PR and **stop**: do not merge it, tag or publish. The first release is a separate run after the merge.
