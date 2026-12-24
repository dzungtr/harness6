# RELEASING.md template

Keep every heading. Write exact commands, not descriptions of them.

```markdown
# Releasing

## Method
Manual or CI, and the tool if there is one.

## Components
| Name | Path | Files carrying the version | Changelog | Tag format |
|---|---|---|---|---|

## Version rule
How the next version is chosen, and which components a release includes.

## Steps
Exact commands in order. Mark the ones CI runs and what triggers them.

## Verify
The command that proves a given version is available to consumers.

## Prerequisites
Credentials and permissions, by name only. Never values.
```
