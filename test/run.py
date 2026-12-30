"""Runs each workflow's inline script against a fake Octokit: python3 test/run.py"""
import json, os, re, pathlib, subprocess, tempfile, yaml
ROOT = pathlib.Path(__file__).resolve().parent.parent
HARNESS = r'''
const [,, script, statePath, failOn] = process.argv
const fs = require('fs')
const state = JSON.parse(fs.readFileSync(statePath)), logs = [], calls = [], summary = []
const core = { warning: (m) => logs.push('WARN ' + m), info: (m) => logs.push(m), setFailed: (m) => { logs.push('FAILED ' + m); process.exitCode = 1 },
  summary: { addRaw(m) { summary.push(m); return this }, write: async () => {} } }
const get = (a) => state.find((r) => r.full_name === `${a.owner}/${a.repo}`)
const octokit = { paginate: async () => structuredClone(state), rest: { apps: {}, repos: {
  update: async (a) => { calls.push('update'); if (get(a).name === failOn || get(a).full_name === failOn) { if (failOn.includes('/')) get(a).visibility = 'private'; throw Object.assign(new Error(get(a).full_name), { status: 422 }) }; get(a).visibility = a.private ? 'private' : 'public' },
  get: async (a) => ({ data: { visibility: get(a).visibility } }),
  replaceAllTopics: async (a) => { calls.push('topics'); get(a).topics = a.names } } } }
const fn = new (Object.getPrototypeOf(async () => {}).constructor)('octokit', 'core', 'context', 'require', fs.readFileSync(script, 'utf8'))
fn(octokit, core, { repo: { owner: 'o', repo: 'tool' } }, require).then(() => fs.writeFileSync('out.json', JSON.stringify({ state, logs, calls, summary: summary.join('\n'), index: fs.existsSync('index/77.json') ? JSON.parse(fs.readFileSync('index/77.json')) : null })))
'''
def repo(name, **kw):
    return {**dict(name=name, full_name=f'o/{name}', owner={'login': 'o'}, visibility='public', fork=False, archived=False, topics=['kept'], html_url='u', description=None, id=sum(map(ord, name)), node_id='n', private=kw.get('visibility') == 'private', temp_clone_token='SECRET'), **kw}
def run(wf, index=(), fail='', extra=(), perms={'metadata': 'read', 'administration': 'write'}):
    steps = yaml.safe_load((ROOT / f'.github/workflows/{wf}.yml').read_text())['jobs']['run']['steps']
    state = [repo('one'), repo('two'), repo('fork', fork=True), repo('old', archived=True), repo('tool'), repo('secret', visibility='private'), repo('hid', visibility='private', topics=['kept', 'visibility-managed']), *extra]
    d = pathlib.Path(tempfile.mkdtemp()); (d / 'index').mkdir()
    if index is not None: (d / 'index/77.json').write_text(json.dumps(index if isinstance(index, dict) else {n: {} for n in index}))
    (d / 's.js').write_text(steps[1]['with']['run']); (d / 'h.js').write_text(HARNESS); (d / 'state.json').write_text(json.dumps(state))
    p = subprocess.run(['node', 'h.js', 's.js', 'state.json', fail], cwd=d, env={'PATH': os.environ['PATH'], 'ACCOUNT': 'o', 'INSTALLATION_ID': '77', 'PERMISSIONS': json.dumps(perms)}, capture_output=True, text=True)
    assert (d / 'out.json').exists(), p.stderr
    r = json.loads((d / 'out.json').read_text())
    out = r['summary'] + ' '.join(r['logs'])
    r['vis'] = {x['name']: x['visibility'] for x in r['state']}; r['topics'] = {x['name']: x['topics'] for x in r['state']}
    # a repo that was private and stays private is never named or saved, and no clone token is saved
    for n in ('secret', 'hid'):
        assert r['vis'][n] == 'public' or (f'o/{n}' not in out and n not in (r['index'] or {})), out
    assert 'SECRET' not in json.dumps(r['index'])
    assert not [u for u in re.findall(r'img.shields.io/[^)]*', out) if '/o/' in u], out
    f = d / 'index/77.permissions.json'; r['perms'] = json.loads(f.read_text()) if f.exists() else None
    r['names'] = sorted(r['index'] or {}); r['code'] = p.returncode
    return r
def line(r, name):
    return next((re.sub(r'!\[([^]]*)\]\([^)]*\)', r'\1', l.split('|')[2]).strip() for l in r['summary'].splitlines() if f'[o/{name}]' in l), None)
ALL = ['fork', 'old', 'one', 'tool', 'two']
r = run('list-public-repos', None); assert r['names'] == ALL and not r['calls'] and r['code'] == 0 and r['index']['one'] == dict(id=sum(map(ord, 'one')), node_id='n', name='one', full_name='o/one', private=False)
assert [line(r, n) for n in ('one', 'fork', 'old')] == ['public', 'public fork', 'public archived'] and '## Public repos: o' in r['summary']
r = run('make-private', ALL); assert r['vis'] == dict(one='private', two='private', fork='public', old='public', tool='public', secret='private', hid='private'), r
assert r['names'] == ['fork', 'old', 'tool'] and r['topics']['one'] == ['kept', 'visibility-managed']
r = run('make-private', ['two', 'secret', 'unknown']); assert r['vis']['one'] == 'public' and r['vis']['two'] == 'private' and r['names'] == ['unknown'], r
assert "1 listed repos can't be reached" in r['summary'] and '1 listed repos were already private' in r['summary'] and 'unknown' not in r['summary']
r = run('make-private', None); assert not r['calls'] and r['index'] is None and line(r, 'one') == 'public not in index'
r = run('make-private', ALL, 'one'); assert r['code'] == 1 and r['topics']['one'] == ['kept'] and 'one' in r['names'] and 'two' not in r['names']
assert line(r, 'one') == 'public failed' and line(r, 'two') == 'public → private'
want = dict(one='public → private', fork='public fork', old='public archived', tool='public this repo', two='public not in index')
r = run('make-private', ['one', 'fork', 'old', 'tool']); assert {n: line(r, n) for n in want} == want, r['summary']
assert any(re.sub(r'\x1b\[\d+m', '', l) == 'o/one: public → private' for l in r['logs']), r['logs']
r = run('make-public', ['one']); assert r['vis']['hid'] == 'public' and r['vis']['secret'] == 'private' and r['topics']['hid'] == ['kept'] and r['names'] == ['hid', 'one']
assert r['index']['hid'] == dict(id=sum(map(ord, 'hid')), node_id='n', name='hid', full_name='o/hid', private=False) and line(r, 'hid') == 'private → public' and line(r, 'one') == 'public already public'
r = run('make-public', [], 'hid'); assert r['code'] == 1 and r['names'] == [] and r['vis']['hid'] == 'private' and '1 hidden repos could not' in r['summary']
store = repo('app-store', full_name='din-vin/app-store', owner={'login': 'din-vin'})
r = run('make-private', ['app-store'], extra=[store]); assert not r['calls'] and r['vis']['app-store'] == 'public' and r['names'] == ['app-store'] and 'needed_by_these_workflows' in r['summary']
ID = lambda n: sum(map(ord, n))
r = run('make-private', {'before-rename': dict(id=ID('one')), 'two': dict(id=999)}); assert r['vis']['one'] == 'private' and r['vis']['two'] == 'public' and r['names'] == ['two'], r
r = run('make-public', {'old-name': dict(id=ID('hid'))}); assert r['names'] == ['hid'], r['names']
P = {'metadata': 'read', 'administration': 'read'}
r = run('list-public-repos', None); assert r['perms'] == dict(can_read_metadata=True, can_change_visibility=True, permissions={'metadata': 'read', 'administration': 'write'}) and 'Can change visibility: yes' in r['summary']
r = run('list-public-repos', None, perms=P); assert r['perms']['can_change_visibility'] is False and r['names'] == ALL and r['code'] == 0
for wf in ('make-private', 'make-public'):
    r = run(wf, ALL, perms=P); assert not r['calls'] and r['names'] == ALL and 'Skipped: the app needs' in r['summary']
# hidden by another app's job while this one failed: the tag must stay
r = run('make-private', ALL, 'o/one'); assert r['vis']['one'] == 'private' and r['topics']['one'] == ['kept', 'visibility-managed']
print('ok')
