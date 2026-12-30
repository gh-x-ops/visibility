// Usage: node scripts/visibility.mjs list|private|public
// Prints counts only. Repository names go to index/repos.json, and only while a repo is public.
import { existsSync, mkdirSync, readFileSync, writeFileSync } from 'node:fs'

const mode = process.argv[2]
const env = process.env
const GITHUB_API = env.GITHUB_API_URL || 'https://api.github.com'
const TOPIC = 'visibility-managed' // marks repos hidden by this tool; only these are made public again
const INDEX = 'index/repos.json'

const words = (s) => (s || '').split(/[\s,]+/).filter(Boolean)
const lower = (s) => words(s).map((w) => w.toLowerCase())
const fail = (message) => { throw new Error(message) }

function need(name) {
  return env[name] || fail(`${name} is not set`)
}

function readIndex() {
  if (!existsSync(INDEX)) return []
  let rows
  try { rows = JSON.parse(readFileSync(INDEX, 'utf8')) } catch { fail(`${INDEX} is not valid JSON`) }
  if (!Array.isArray(rows) || rows.some((r) => typeof r?.full_name !== 'string')) fail(`Every entry in ${INDEX} needs a full_name`)
  return rows
}

async function json(url, init, what) {
  const res = await fetch(url, init)
  const body = await res.json().catch(() => ({}))
  if (!res.ok) fail(`${what} (HTTP ${res.status}, ${[body.error, body.status, body.code].filter(Boolean).join(' ') || 'no detail'})`)
  return body
}

// GitHub OIDC token -> our Vercel endpoint -> GitHub App token from Vercel Connect.
async function connectToken(org) {
  const oidcUrl = new URL(need('ACTIONS_ID_TOKEN_REQUEST_URL'))
  oidcUrl.searchParams.set('audience', 'repo-visibility')
  const oidc = await json(oidcUrl, { headers: { authorization: `Bearer ${need('ACTIONS_ID_TOKEN_REQUEST_TOKEN')}` } }, 'GitHub refused an OIDC token')
  console.log(`::add-mask::${oidc.value}`)
  const { token } = await json(need('TOKEN_ENDPOINT'), {
    method: 'POST',
    headers: { authorization: `Bearer ${oidc.value}`, 'content-type': 'application/json' },
    body: JSON.stringify({ org }),
  }, 'The token endpoint refused a token')
  if (!token) fail('The token endpoint returned no token')
  console.log(`::add-mask::${token}`)
  return token
}

async function github(token, method, path, body) {
  const res = await fetch(GITHUB_API + path, {
    method,
    headers: {
      authorization: `Bearer ${token}`,
      accept: 'application/vnd.github+json',
      'x-github-api-version': '2022-11-28',
      'user-agent': 'repo-visibility',
    },
    body: body && JSON.stringify(body),
  })
  // Never include the path or response text: both can name a private repo.
  if (!res.ok) fail(`GitHub ${method} failed (HTTP ${res.status})`)
  return res.json()
}

async function installationRepos(token) {
  const all = []
  for (let page = 1; ; page++) {
    const { repositories } = await github(token, 'GET', `/installation/repositories?per_page=100&page=${page}`)
    all.push(...repositories)
    if (repositories.length < 100) return all
  }
}

const topicsPath = (repo) => `/repos/${repo.full_name}/topics`

async function hide(token, repo) {
  const names = repo.topics ?? []
  // Tag first, so a hidden repo can always be found again.
  await github(token, 'PUT', topicsPath(repo), { names: [...new Set([...names, TOPIC])] })
  try {
    await github(token, 'PATCH', `/repos/${repo.full_name}`, { private: true })
  } catch (err) {
    await github(token, 'PUT', topicsPath(repo), { names }).catch(() => {})
    throw err
  }
  repo.private = true
}

async function unhide(token, repo) {
  await github(token, 'PATCH', `/repos/${repo.full_name}`, { private: false })
  repo.private = false
  repo.topics = repo.topics.filter((t) => t !== TOPIC)
  await github(token, 'PUT', topicsPath(repo), { names: repo.topics })
}

const isPublic = (r) => r.private === false && (r.visibility ?? 'public') !== 'internal'
const key = (r) => r.full_name.toLowerCase()

const toRow = (r) => ({
  full_name: r.full_name,
  html_url: r.html_url,
  description: r.description,
  default_branch: r.default_branch,
  archived: r.archived,
  fork: r.fork,
})

function writeIndex(rows) {
  rows.sort((a, b) => a.full_name.localeCompare(b.full_name))
  mkdirSync('index', { recursive: true })
  writeFileSync(INDEX, JSON.stringify(rows, null, 2) + '\n')
  console.log(`The index lists ${rows.length} public repos`)
}

async function main() {
  if (!['list', 'private', 'public'].includes(mode)) fail('Mode must be list, private or public')
  // Anything but an explicit false is a dry run.
  const dryRun = env.DRY_RUN !== 'false'
  const rows = mode === 'list' ? [] : readIndex()
  const orgs = words(need('CONNECT_ORGS'))
  const excluded = new Set([...lower(env.EXCLUDE_REPOS), need('GITHUB_REPOSITORY').toLowerCase()])

  // Load every org before changing anything, so one failure cannot leave a partial index.
  const loaded = []
  for (const org of orgs) {
    const token = await connectToken(org)
    const repos = await installationRepos(token)
    if (repos.some((r) => r.owner.login.toLowerCase() !== org.toLowerCase())) fail('A token covered a different org than requested')
    loaded.push({ token, repos })
  }
  const everything = loaded.flatMap((l) => l.repos)
  if (mode === 'list') return writeIndex(everything.filter(isPublic).map(toRow))

  // "private" acts on the index file as it is now, edits included.
  // "public" acts on the topic, because hidden repos are never written to a file.
  const listed = new Set(rows.map(key))
  const eligible = (r) =>
    !excluded.has(key(r)) &&
    !r.archived &&
    // GitHub does not allow a fork of a public repo to be made private.
    (mode === 'private' ? listed.has(key(r)) && isPublic(r) && !r.fork : r.private === true && (r.topics ?? []).includes(TOPIC))
  const work = loaded.flatMap(({ token, repos }) => repos.filter(eligible).map((repo) => ({ token, repo })))
  if (mode === 'private') console.log(`The index lists ${listed.size} repos, ${listed.size - work.length} of them skipped`)
  console.log(`${dryRun ? 'Dry run: would make' : 'Making'} ${work.length} repos ${mode}`)
  if (dryRun) return

  let failures = 0
  for (const { token, repo } of work) {
    try {
      await (mode === 'private' ? hide : unhide)(token, repo)
    } catch (err) {
      failures++
      console.log(`::error::One repo failed: ${err.message}`)
    }
  }
  console.log(`Changed ${work.length - failures}, failed ${failures}`)

  // Keep manual edits: drop what is private now, add what was restored.
  const nowPrivate = new Set(everything.filter((r) => !isPublic(r)).map(key))
  const restored = mode === 'public' ? work.map((w) => w.repo).filter((r) => isPublic(r) && !listed.has(key(r))).map(toRow) : []
  writeIndex([...rows.filter((r) => !nowPrivate.has(key(r))), ...restored])
  if (failures) process.exitCode = 1
}

main().catch((err) => {
  console.log(`::error::${err.message}`)
  process.exitCode = 1
})
