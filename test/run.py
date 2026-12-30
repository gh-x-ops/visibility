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
  update: async (a) => { calls.push('update'); if (get(a).name === failOn) throw Object.assign(new Error(get(a).full_name), { status: 422 }); get(a).visibility = a.private ? 'private' : 'public' },
  replaceAllTopics: async (a) => { calls.push('topics'); get(a).topics = a.names } } } }
const fn = new (Object.getPrototypeOf(async () => {}).constructor)('octokit', 'core', 'context', 'require', fs.readFileSync(script, 'utf8'))
fn(octokit, core, { repo: { owner: 'o', repo: 'tool' } }, require).then(() => fs.writeFileSync('out.json', JSON.stringify({ state, logs, calls, summary: summary.join('\n'), index: JSON.parse(fs.readFileSync('index/repos.json')) })))
'''
def repo(name, **kw):
    return {**dict(name=name, full_name=f'o/{name}', owner={'login': 'o'}, visibility='public', fork=False, archived=False, topics=['kept'], html_url='u', description=None), **kw}
def run(wf, dry=None, index=(), fail=''):
    steps = yaml.safe_load((ROOT / f'.github/workflows/{wf}.yml').read_text())['jobs']['run']['steps']
    state = [repo('one'), repo('two'), repo('fork', fork=True), repo('old', archived=True), repo('tool'), repo('secret', visibility='private'), repo('hid', visibility='private', topics=['kept', 'visibility-managed'])]
    d = pathlib.Path(tempfile.mkdtemp()); (d / 'index').mkdir()
    (d / 'index/repos.json').write_text(json.dumps([{'full_name': n} for n in index]))
    (d / 's.js').write_text(steps[1]['with']['run']); (d / 'h.js').write_text(HARNESS); (d / 'state.json').write_text(json.dumps(state))
    env = {'PATH': os.environ['PATH'], **({} if dry is None else {'DRY_RUN': dry})}
    p = subprocess.run(['node', 'h.js', 's.js', 'state.json', fail], cwd=d, env=env, capture_output=True, text=True)
    assert (d / 'out.json').exists(), p.stderr
    r = json.loads((d / 'out.json').read_text())
    out = r['summary'] + ' '.join(r['logs'])  # a repo that was private and stays private is never named
    assert not [x for x in r['state'] if x['visibility'] == 'private' and x['name'] in ('secret', 'hid') and x['full_name'] in out], out
    assert not [u for u in re.findall(r'shields.io/[^)]*', out) if 'o/' in u[10:].replace('shields.io/', '')], out
    r['vis'] = {x['name']: x['visibility'] for x in r['state']}; r['topics'] = {x['name']: x['topics'] for x in r['state']}
    r['names'] = [x['full_name'] for x in r['index']]; r['code'] = p.returncode
    return r
ALL = ['o/fork', 'o/old', 'o/one', 'o/tool', 'o/two']
r = run('list-public-repos'); assert r['names'] == ALL and not r['calls'] and r['code'] == 0
for dry in (None, '', 'true'):
    for wf in ('make-private', 'make-public'):
        r = run(wf, dry, ALL); assert not r['calls'] and r['names'] == ALL and 'dry run' in r['summary']
r = run('make-private', 'false', ALL); assert r['vis'] == dict(one='private', two='private', fork='public', old='public', tool='public', secret='private', hid='private'), r
assert r['names'] == ['o/fork', 'o/old', 'o/tool'] and r['topics']['one'] == ['kept', 'visibility-managed']
r = run('make-private', 'false', ['o/two', 'o/secret', 'x/unknown']); assert r['vis']['one'] == 'public' and r['vis']['two'] == 'private' and r['names'] == ['x/unknown'] and "1 listed repos can't be reached" in r['summary'] and '1 listed repos were already private' in r['summary'] and 'x/unknown' not in r['summary']
r = run('make-private', 'false', ALL, 'one'); assert r['code'] == 1 and r['topics']['one'] == ['kept'] and 'o/one' in r['names'] and 'o/two' not in r['names']
r = run('make-public', 'false', ['o/one']); assert r['vis']['hid'] == 'public' and r['vis']['secret'] == 'private' and r['topics']['hid'] == ['kept'] and r['names'] == ['o/hid', 'o/one']
r = run('make-public', 'false', [], 'hid'); assert r['code'] == 1 and r['names'] == [] and r['vis']['hid'] == 'private'
def line(r, name):
    return next((re.sub(r'!\[([^]]*)\]\([^)]*\)', r'\1', l.split('|')[2]).strip() for l in r['summary'].splitlines() if f'[o/{name}]' in l), None)
r = run('list-public-repos'); assert [line(r, n) for n in ('one', 'fork', 'old')] == ['public', 'public fork', 'public archived']
want = dict(one='public → private', fork='public fork', old='public archived', tool='public this repo', two='public not in index')
r = run('make-private', 'false', ['o/one', 'o/fork', 'o/old', 'o/tool']); assert {n: line(r, n) for n in want} == want, r['summary']
assert any(re.sub(r'\x1b\[\d+m', '', l) == 'o/one: public → private' for l in r['logs']), r['logs']
r = run('make-private', 'true', ALL); assert line(r, 'one') == 'public → private dry run'
r = run('make-private', 'false', ALL, 'one'); assert line(r, 'one') == 'public failed' and line(r, 'two') == 'public → private'
r = run('make-public', 'false', []); assert line(r, 'hid') == 'private → public' and line(r, 'one') == 'public already public'
r = run('make-public', 'true', []); assert '1 hidden repos would' in r['summary']
print('ok')
