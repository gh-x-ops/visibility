# Repo visibility

Indexes the public repos of every GitHub App installation that app-store lets each workflow use, and switches them between public and private.

| Workflow | What it does |
| --- | --- |
| List public repos | Writes every public repo to `index/<installation ID>.json`, replacing any edits. |
| Make repos private | Hides the repos listed in those files, then removes them from the files. |
| Make repos public | Restores every repo hidden by this tool, then adds it back to its file. |

The installation ID stays the same when an account is renamed. Each run page shows which ID belongs to which account. Each file maps a repo's name to its `id`, `node_id`, `name`, `full_name` and `private`. A repo renamed after listing is still found by its `id`. To keep a repo public, delete its entry on `main` before running "Make repos private". **There is no dry run, so review the files first.**

The listing also writes `index/<installation ID>.permissions.json`, with the permissions the account granted the app and two answers: `can_read_metadata` and `can_change_visibility` (Administration write). An app-store rule can still give a workflow less than that. The other two workflows check the permissions live and skip an account where the app can't change visibility.

Each workflow runs one job per account. Fill in `account` to run on only one.

Each job lists its repos one per line with coloured badges, in the summary and the log, for example `public → private` or `public fork`. A repo that was private and stays private is only counted, never named.

A hidden repo gets the topic `visibility-managed`. Only repos with that topic are made public again, so a repo that was private before is never exposed. Archived repos, this repo, and forks when hiding are skipped. So is `din-vin/app-store`, because these workflows stop working if it is private. GitHub does not allow a public fork to be made private.

**Making a repo private permanently removes its stars and watchers and detaches its public forks.** Making it public again does not bring them back.

Names of repos that were public stay in this repo's git history, so keep this repo private.

## Token

No secret is stored here. Each workflow trades its GitHub OIDC token for a GitHub App token with the [`din-vin/app-store`](https://github.com/din-vin/app-store) action. That service needs one rule per workflow, with repository ID `1518187992`, all installed repositories and every installation:

| Workflow ref | Permissions |
| --- | --- |
| `gh-app-tests/repo-visibility/.github/workflows/list-public-repos.yml@refs/heads/main` | `metadata: read` |
| `gh-app-tests/repo-visibility/.github/workflows/make-private.yml@refs/heads/main` | `metadata: read`, `administration: write` |
| `gh-app-tests/repo-visibility/.github/workflows/make-public.yml@refs/heads/main` | `metadata: read`, `administration: write` |

The branch decides the app. Rules for `gh-repo-meta` end in `@refs/heads/main`. Rules for `gh-repo-meta-test` have the same three workflows and permissions, ending in `@refs/heads/dev`. Each branch keeps its own index files, and a run from any other branch gets no token.

No app ID is set here. app-store returns every installation its rules allow the workflow to use, for any app, and each gets one job. Adding a rule for another app adds its installations too.

## Tests

`python3 test/run.py` runs each workflow's inline script against a fake GitHub. It needs Node.js and PyYAML.
