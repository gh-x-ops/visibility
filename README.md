# Repo visibility

Indexes the public repos that a GitHub App can reach, and switches them between public and private.

| Workflow | What it does |
| --- | --- |
| List public repos | Writes every public repo to `index/repos.json`, replacing any edits. |
| Make repos private | Hides the repos listed in `index/repos.json`, then removes them from it. |
| Make repos public | Restores every repo hidden by this tool, then adds it back to the index. |

To keep a repo public, delete its entry from `index/repos.json` on `main` between the two runs.

Both visibility workflows are dry runs unless you untick `dry_run`. Logs show counts only, never repo names.

A hidden repo gets the topic `visibility-managed`. Only repos with that topic are made public again, so a repo that was private before is never exposed. Archived repos are skipped, and so are forks when hiding, because GitHub does not allow a public fork to be made private.

**Making a repo private permanently removes its stars and watchers and detaches its public forks.** Making it public again does not bring them back.

Names of repos that were public stay in this repo's git history, so keep this repo private.

## How the token works

No secret is stored in GitHub. A workflow sends its GitHub OIDC token to a small endpoint (`service/`) in the `repo-visibility` Vercel project. The endpoint checks the token, then asks the Vercel Connect connector `github/gh` for a GitHub App token.

It answers only the three workflows above, in this repo, started by hand on `main`, for the orgs in `ALLOWED_ORGS`. The listing workflow gets `metadata: read`. The other two also get `administration: write`.

## Setup

1. Give the `gh-repo-store` GitHub App **Administration: read and write**, and accept the change in `gh-app-tests`.
2. Link the connector to the `repo-visibility` Vercel project, for production.
3. Set these production environment variables on that project, then deploy `service/` to production:

| Variable | Value |
| --- | --- |
| `REPOSITORY` | `gh-app-tests/repo-visibility` |
| `REPOSITORY_ID` | This repo's numeric ID, so a repo recreated under the same name gets no access |
| `ALLOWED_ORGS` | `gh-app-tests` |
| `CONNECTOR` | `scl_mVCBjCfhxfah5JVSR6dA3g` |

4. In this repo, set these Actions variables:

| Variable | Value |
| --- | --- |
| `TOKEN_ENDPOINT` | `https://<production domain>/api/token` |
| `CONNECT_ORGS` | `gh-app-tests` (separate several orgs with commas) |
| `EXCLUDE_REPOS` | Optional. `owner/name` list that is never changed |

## Tests

`node --test test/*.mjs`, and `npm ci && npm test` in `service/`.
