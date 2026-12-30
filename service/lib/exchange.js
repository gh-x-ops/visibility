// Trades a GitHub Actions OIDC token from one repo's workflows for a GitHub App token from Vercel Connect.
export const ISSUER = 'https://token.actions.githubusercontent.com'
export const AUDIENCE = 'repo-visibility'

const READ = ['metadata:read']
const WRITE = ['metadata:read', 'administration:write']
// The workflow file decides the permissions. The caller cannot ask for more.
const WORKFLOWS = {
  'list-public-repos.yml': READ,
  'make-private.yml': WRITE,
  'make-public.yml': WRITE,
}

const reply = (status, body) =>
  Response.json(body, { status, headers: { 'cache-control': 'no-store', pragma: 'no-cache' } })

const words = (s) => (s || '').toLowerCase().split(/[\s,]+/).filter(Boolean)

/** Permissions for a verified token, or null when the caller is not allowed. */
export function permissionsFor(claims, env) {
  const { REPOSITORY: repository, REPOSITORY_ID: repositoryId } = env
  if (!repository || !repositoryId) throw new Error('REPOSITORY and REPOSITORY_ID must be set')
  if (claims.repository !== repository || String(claims.repository_id) !== repositoryId) return null
  if (claims.ref !== 'refs/heads/main' || claims.event_name !== 'workflow_dispatch') return null
  const prefix = `${repository}/.github/workflows/`
  const suffix = '@refs/heads/main'
  const ref = claims.job_workflow_ref
  if (typeof ref !== 'string' || !ref.startsWith(prefix) || !ref.endsWith(suffix)) return null
  const file = ref.slice(prefix.length, -suffix.length)
  return Object.hasOwn(WORKFLOWS, file) ? WORKFLOWS[file] : null
}

export function createHandler({ verify, getTokenResponse, env }) {
  return async function handler(req) {
    const oidc = /^Bearer (\S+)$/i.exec(req.headers.get('authorization') ?? '')?.[1]
    if (!oidc) return reply(401, { error: 'missing_token' })
    let claims
    try {
      claims = await verify(oidc)
    } catch {
      return reply(401, { error: 'invalid_token' })
    }
    const permissions = permissionsFor(claims, env)
    if (!permissions) return reply(403, { error: 'workflow_not_allowed' })

    const { org } = (await req.json().catch(() => null)) ?? {}
    if (typeof org !== 'string' || !words(env.ALLOWED_ORGS).includes(org.toLowerCase())) {
      return reply(403, { error: 'org_not_allowed' })
    }
    try {
      const { token, expiresAt } = await getTokenResponse(env.CONNECTOR, {
        subject: { type: 'app' },
        authorizationDetails: [{ type: 'github_app_installation', org, permissions }],
      })
      return reply(200, { token, expiresAt })
    } catch (err) {
      console.error('Connect refused a token', err?.status, err?.code)
      return reply(502, { error: 'connect_failed', status: err?.status, code: err?.code })
    }
  }
}
