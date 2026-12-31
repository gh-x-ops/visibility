# Visibility

Shared GitHub Actions workflows that list the public repos of GitHub App installations and switch them between public and private.

| Workflow | What it does |
| --- | --- |
| `list-public-repos.yml` | Writes every public repo to `index/<installation ID>.json`, replacing any edits, and the app's permissions to `index/<installation ID>.permissions.json`. |
| `make-private.yml` | Hides the repos listed in those files, then removes them from the files. A repo that is already private is treated as done. |
| `verify-private.yml` | Checks every repo that is public or was hidden by **Make repos private**, and shows all accounts in one table. |
| `make-public.yml` | Restores every repo hidden by this tool, then adds it back to its file. |

This repo only holds the workflows. Small caller repos run them, one per GitHub App. The naming pattern is `<name>` for the shared workflows and `<name>-<app ID>` for each caller, so here `visibility-<app ID>`. The index files live in the caller repo.

## Add a caller repo

1. Create a private repo named `visibility-<app ID>`.
2. Add one workflow file for each workflow you want. This one runs `list-public-repos.yml`; the others differ only in the name and the `uses:` line. Verify needs `contents: read` instead of `contents: write`:

```yaml
name: List public repos

on:
  workflow_dispatch:
    inputs:
      account:
        description: Only this account. Empty means every account app-store allows.
        type: string
        default: ''

permissions:
  actions: read
  contents: write
  id-token: write

jobs:
  run:
    uses: gh-x-ops/visibility/.github/workflows/list-public-repos.yml@main
    with:
      account: ${{ inputs.account }}
```

3. In app-store, add one rule per workflow to that app, with the caller repo's numeric ID:

| Workflow ref | Permissions |
| --- | --- |
| `gh-x-ops/visibility/.github/workflows/list-public-repos.yml@refs/heads/main` | `metadata: read` |
| `gh-x-ops/visibility/.github/workflows/make-private.yml@refs/heads/main` | `metadata: read`, `administration: write` |
| `gh-x-ops/visibility/.github/workflows/verify-private.yml@refs/heads/main` | `metadata: read` |
| `gh-x-ops/visibility/.github/workflows/make-public.yml@refs/heads/main` | `metadata: read`, `administration: write` |

For each rule, choose all installed repositories and every installation. Set callers to the caller repo, for example `din-vin/visibility-<app ID>`.

The workflow ref names the file in this repo, whichever repo calls it. GitHub puts the calling repo's ID in the token, so that ID decides which app a caller can use.

This repo is public, so any repo can call it. The app-store rules decide which callers get a token: each rule only accepts its own caller repo ID.

## How it works

- Each file maps a repo's name to its `id`, `node_id`, `name`, `full_name` and `private`. A renamed repo is still found by its `id`, and a renamed account keeps its file.
- There is no dry run. Review the files before running `make-private.yml`. Set `account` to run on one account only.
- Each run lists its repos one per line with coloured badges, for example `public → private`. A repo that was private and stays private is only counted, never named. Verify also names the private repos that **Make repos private** hid, found by their topic.
- Each account gets its own summary table, shown when its job finishes. An account with nothing to show gets none. Verify writes one table for all accounts at the end. On a rerun, the table also includes what that job did before, one row per repo, with a link to the previous run below.
- To include an older run that can't be rerun, start a new run and put its link in `previous_run` (**Make repos private** and **Make repos public**).
- A hidden repo gets the topic `visibility-managed`. Only repos with that topic are made public again, so a repo that was private before is never exposed.
- Skipped: archived repos, forks when hiding (GitHub does not allow a public fork to be made private), the caller repo, this repo, and `din-vin/app-store`, which the workflows depend on. Verify allows those same public leftovers.
- An account where the app can't change visibility (Administration write) is skipped, with a message.
- After **Make repos private**, run **Verify repos private**. It fails if an indexed repo that can be hidden is still public.

**Making a repo private permanently removes its stars and watchers and detaches its public forks.** Making it public again does not bring them back.
