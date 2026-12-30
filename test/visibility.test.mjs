import { test } from 'node:test'
import assert from 'node:assert/strict'
import { createServer } from 'node:http'
import { spawn } from 'node:child_process'
import { mkdirSync, mkdtempSync, readFileSync, writeFileSync } from 'node:fs'
import { tmpdir } from 'node:os'
import { join, resolve } from 'node:path'

const SCRIPT = resolve('scripts/visibility.mjs')
const repo = (full_name, extra = {}) => ({
  full_name, owner: { login: full_name.split('/')[0] }, private: false, archived: false, fork: false,
  topics: ['kept'], html_url: `https://github.com/${full_name}`, description: null, default_branch: 'main', ...extra,
})

const ALL = ['a/one', 'a/forked', 'a/keep', 'b/tool', 'b/two', 'a/bulk0']
async function run(mode, dryRun, { failPatch, listed = ALL } = {}) {
  const state = {
    a: [repo('a/one'), repo('a/old-secret', { private: true }), repo('a/forked', { fork: true }), repo('a/keep')],
    b: [repo('b/hidden', { private: true, topics: ['visibility-managed', 'kept'] }), repo('b/tool'), repo('b/two')],
  }
  for (let i = 0; i < 100; i++) state.a.push(repo(`a/bulk${i}`, { archived: true }))
  const requests = []
  const server = createServer(async (req, res) => {
    let raw = ''
    for await (const c of req) raw += c
    const body = raw ? JSON.parse(raw) : {}
    const url = new URL(req.url, 'http://x')
    const send = (code, data) => res.writeHead(code).end(JSON.stringify(data))
    if (url.pathname === '/oidc') return send(200, { value: `oidc-${url.searchParams.get('audience')}` })
    if (url.pathname === '/token') {
      assert.equal(req.headers.authorization, 'Bearer oidc-repo-visibility')
      return send(200, { token: `tok-${body.org}` })
    }
    const org = req.headers.authorization.replace('Bearer tok-', '')
    if (url.pathname === '/installation/repositories') {
      const p = Number(url.searchParams.get('page'))
      return send(200, { repositories: state[org].slice((p - 1) * 100, p * 100) })
    }
    const [, , owner, name, topics] = url.pathname.split('/')
    const r = state[org].find((x) => x.full_name === `${owner}/${name}`)
    requests.push({ method: req.method, path: url.pathname })
    if (topics) r.topics = body.names
    else if (failPatch === r.full_name) return send(422, { message: r.full_name })
    else r.private = body.private
    send(200, {})
  })
  await new Promise((ok) => server.listen(0, '127.0.0.1', ok))
  const cwd = mkdtempSync(join(tmpdir(), 'rv-'))
  mkdirSync(join(cwd, 'index'))
  writeFileSync(join(cwd, 'index/repos.json'), JSON.stringify(listed.map((full_name) => ({ full_name }))))
  const base = `http://127.0.0.1:${server.address().port}`
  const child = spawn(process.execPath, [SCRIPT, mode], {
    cwd,
    env: {
      PATH: process.env.PATH, GITHUB_API_URL: base, TOKEN_ENDPOINT: `${base}/token`,
      ACTIONS_ID_TOKEN_REQUEST_URL: `${base}/oidc?v=1`, ACTIONS_ID_TOKEN_REQUEST_TOKEN: 'r',
      ...(dryRun === undefined ? {} : { DRY_RUN: dryRun }), GITHUB_REPOSITORY: 'b/tool', CONNECT_ORGS: 'a, b', EXCLUDE_REPOS: 'a/keep',
    },
  })
  let out = ''
  child.stdout.on('data', (d) => (out += d))
  child.stderr.on('data', (d) => (out += d))
  const code = await new Promise((ok) => child.on('close', ok))
  server.close()
  const file = join(cwd, 'index/repos.json')
  const index = JSON.parse(readFileSync(file, 'utf8')).map((r) => r.full_name)
  const find = (n) => Object.values(state).flat().find((r) => r.full_name === n)
  // No repo name may ever reach the log.
  for (const r of Object.values(state).flat()) assert(!out.includes(r.full_name), `log names ${r.full_name}`)
  return { code, out, index, find, requests, changes: requests.filter((r) => r.method) }
}

test('list indexes public repos only, read-only, across pages and orgs', async () => {
  const r = await run('list')
  assert.equal(r.code, 0, r.out)
  assert.equal(r.index.length, 105)
  assert(!r.index.includes('a/old-secret') && !r.index.includes('b/hidden'))
  assert.equal(r.changes.length, 0)
})

test('dry run is the default and changes nothing', async () => {
  for (const dry of [undefined, '', 'true']) {
    const r = await run('private', dry)
    assert.equal(r.code, 0, r.out)
    assert.match(r.out, /would make 2 repos private/)
    assert.equal(r.changes.length, 0)
    assert.deepEqual(r.index, ALL)
  }
})

test('private hides eligible repos, tags them and drops them from the index', async () => {
  const r = await run('private', 'false')
  assert.equal(r.code, 0, r.out)
  for (const n of ['a/one', 'b/two']) {
    assert.equal(r.find(n).private, true)
    assert.deepEqual(r.find(n).topics, ['kept', 'visibility-managed'])
    assert(!r.index.includes(n))
  }
  for (const n of ['a/forked', 'a/keep', 'b/tool']) assert.equal(r.find(n).private, false)
})

test('public restores only tagged repos', async () => {
  const r = await run('public', 'false')
  assert.equal(r.code, 0, r.out)
  assert.equal(r.find('b/hidden').private, false)
  assert.deepEqual(r.find('b/hidden').topics, ['kept'])
  assert.equal(r.find('a/old-secret').private, true)
  assert(r.index.includes('b/hidden'))
})

test('entries deleted from the index stay public and stay out of it', async () => {
  const r = await run('private', 'false', { listed: ['b/two'] })
  assert.equal(r.code, 0, r.out)
  assert.equal(r.find('b/two').private, true)
  assert.equal(r.find('a/one').private, false)
  assert.deepEqual(r.index, [])
})

test('listing an unknown repo or one that is already private does nothing', async () => {
  const r = await run('private', 'false', { listed: ['a/old-secret', 'zz/unknown'] })
  assert.equal(r.code, 0, r.out)
  assert.equal(r.changes.length, 0)
  assert(!r.index.includes('a/old-secret'))
})

test('a failed change is undone, reported without a name, and others continue', async () => {
  const r = await run('private', 'false', { failPatch: 'a/one' })
  assert.equal(r.code, 1)
  assert.deepEqual(r.find('a/one').topics, ['kept'])
  assert(r.index.includes('a/one') && !r.index.includes('b/two'))
})
