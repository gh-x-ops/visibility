import { test } from 'node:test'
import assert from 'node:assert/strict'
import { SignJWT, generateKeyPair, jwtVerify } from 'jose'
import { AUDIENCE, ISSUER, createHandler } from './lib/exchange.js'

const R = 'acme/tool'
const env = { REPOSITORY: R, REPOSITORY_ID: '42', ALLOWED_ORGS: 'acme', CONNECTOR: 'scl_x' }
const wf = (f, ref = 'refs/heads/main') => `${R}/.github/workflows/${f}@${ref}`
const good = { repository: R, repository_id: '42', ref: 'refs/heads/main', event_name: 'workflow_dispatch', job_workflow_ref: wf('make-private.yml') }
const { privateKey, publicKey } = await generateKeyPair('RS256')
const other = await generateKeyPair('RS256')

async function call(claims = {}, { org = 'acme', aud = AUDIENCE, iss = ISSUER, exp = '5m', key = privateKey, connect, auth } = {}) {
  const asked = []
  const jwt = await new SignJWT({ ...good, ...claims }).setProtectedHeader({ alg: 'RS256' }).setIssuer(iss).setAudience(aud).setExpirationTime(exp).sign(key)
  const handler = createHandler({
    env,
    verify: async (t) => (await jwtVerify(t, publicKey, { issuer: ISSUER, audience: AUDIENCE, algorithms: ['RS256'] })).payload,
    getTokenResponse: connect ?? (async (c, p) => (asked.push([c, p]), { token: 'ghs_x', expiresAt: 1 })),
  })
  const res = await handler(new Request('https://x/api/token', { method: 'POST', headers: { authorization: auth ?? `Bearer ${jwt}` }, body: JSON.stringify({ org }) }))
  return { status: res.status, body: await res.json(), cache: res.headers.get('cache-control'), asked }
}

test('each workflow gets only its own permissions', async () => {
  for (const [file, last] of [['list-public-repos.yml', 'metadata:read'], ['make-private.yml', 'administration:write'], ['make-public.yml', 'administration:write']]) {
    const r = await call({ job_workflow_ref: wf(file) })
    assert.equal(r.status, 200)
    assert.equal(r.cache, 'no-store')
    assert.equal(r.asked[0][0], 'scl_x')
    assert.equal(r.asked[0][1].authorizationDetails[0].org, 'acme')
    assert.equal(r.asked[0][1].authorizationDetails[0].permissions.at(-1), last)
  }
})

test('wrong repo, id, branch, event or workflow is refused', async () => {
  for (const c of [
    { repository: 'evil/tool' }, { repository_id: '43' }, { ref: 'refs/heads/x' }, { event_name: 'pull_request' },
    { job_workflow_ref: wf('other.yml') }, { job_workflow_ref: wf('make-private.yml', 'refs/heads/x') },
    { job_workflow_ref: 'evil/tool/.github/workflows/make-private.yml@refs/heads/main' }, { job_workflow_ref: undefined },
    { job_workflow_ref: wf('constructor') },
  ]) {
    const r = await call(c)
    assert.equal(r.status, 403, JSON.stringify(c))
    assert.equal(r.asked.length, 0)
  }
})

test('missing, forged, expired or misdirected tokens are refused', async () => {
  for (const o of [{ auth: '' }, { auth: 'Bearer junk' }, { key: other.privateKey }, { exp: '-5m' }, { aud: 'x' }, { iss: 'https://evil' }]) {
    const r = await call({}, o)
    assert.equal(r.status, 401)
    assert.equal(r.asked.length, 0)
  }
})

test('only allowed orgs, and Connect errors carry no detail', async () => {
  assert.equal((await call({}, { org: 'other' })).status, 403)
  assert.equal((await call({}, { org: null })).status, 403)
  const r = await call({}, { connect: async () => { throw Object.assign(new Error('secret'), { status: 403, code: 'forbidden' }) } })
  assert.deepEqual([r.status, r.body], [502, { error: 'connect_failed', status: 403, code: 'forbidden' }])
})
