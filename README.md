# Repo visibility

Indexes the public repos in this org and switches them between public and private.

| Workflow | What it does |
| --- | --- |
| List public repos | Writes every public repo to `index/repos.json`, replacing any edits. |
| Make repos private | Hides the repos listed in `index/repos.json`, then removes them from it. |
| Make repos public | Restores every repo hidden by this tool, then adds it back to the index. |

To keep a repo public, delete its entry from `index/repos.json` on `main` between the two runs.

Both visibility workflows are dry runs unless you untick `dry_run`. Each run lists its repos one per line with coloured badges, in the summary and the log, for example `public → private` or `public fork`. A repo that was private and stays private is only counted, never named.

A hidden repo gets the topic `visibility-managed`. Only repos with that topic are made public again, so a repo that was private before is never exposed. Archived repos, this repo, and forks when hiding are skipped. GitHub does not allow a public fork to be made private.

**Making a repo private permanently removes its stars and watchers and detaches its public forks.** Making it public again does not bring them back.

Names of repos that were public stay in this repo's git history, so keep this repo private.

## Token

No secret is stored here. Each workflow trades its GitHub OIDC token for a GitHub App token with the [`din-vin/app-store`](https://github.com/din-vin/app-store) action. That service needs one rule per workflow, with repository ID `1518187992` and all installed repositories:

| Workflow ref | Permissions |
| --- | --- |
| `gh-app-tests/repo-visibility/.github/workflows/list-public-repos.yml@refs/heads/main` | `metadata: read` |
| `gh-app-tests/repo-visibility/.github/workflows/make-private.yml@refs/heads/main` | `metadata: read`, `administration: write` |
| `gh-app-tests/repo-visibility/.github/workflows/make-public.yml@refs/heads/main` | `metadata: read`, `administration: write` |

The workflows use the GitHub App `gh-repo-meta` (ID 6468060), installed on all repos in this org.

## Tests

`python3 test/run.py` runs each workflow's inline script against a fake GitHub. It needs Node.js and PyYAML.
