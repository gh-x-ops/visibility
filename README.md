# Repo visibility

Indexes the public repos in this org and switches them between public and private.

| Workflow | What it does |
| --- | --- |
| List public repos | Writes every public repo to `index/repos.json`, replacing any edits. |
| Make repos private | Hides the repos listed in `index/repos.json`, then removes them from it. |
| Make repos public | Restores every repo hidden by this tool, then adds it back to the index. |

To keep a repo public, delete its entry from `index/repos.json` on `main` between the two runs.

Both visibility workflows are dry runs unless you untick `dry_run`. Logs show counts only, never repo names.

A hidden repo gets the topic `visibility-managed`. Only repos with that topic are made public again, so a repo that was private before is never exposed. Archived repos, this repo, and forks when hiding are skipped. GitHub does not allow a public fork to be made private.

**Making a repo private permanently removes its stars and watchers and detaches its public forks.** Making it public again does not bring them back.

Names of repos that were public stay in this repo's git history, so keep this repo private.

## Token

No secret is stored here. Each run:

1. trades its GitHub OIDC token for a short-lived Vercel CLI token, through a Vercel OIDC policy that accepts only `main` of this repo;
2. runs `vercel env pull`, which returns a token for the `repo-visibility` Vercel project;
3. sends that token to Vercel Connect, which returns a GitHub App token for this org.

The listing workflow asks for `metadata:read`. The other two also ask for `administration:write`. The workflow chooses these permissions, not Vercel, so anyone who can change `main` can get write access. Don't add secrets to the Vercel project, because the workflows can read its production variables.

Vercel needs the connector linked to the project's development environment, and an OIDC policy allowing `env pull (production)` for that project.

Actions variables: `VERCEL_ORG_ID` (team ID), `VERCEL_PROJECT_ID` and `VERCEL_CONNECTOR_ID` (`scl_...`).

## Tests

`python3 test/run.py` runs each workflow's inline script against a fake GitHub. It needs Node.js and PyYAML.
