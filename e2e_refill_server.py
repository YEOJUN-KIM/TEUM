"""Disposable browser fixture; synthetic content, mock SIWC, loopback only."""
import testguard  # Protect/fingerprint the live DB before application imports.
import copy
import json
import sys
import httpx
import e2e_server as fixture
import catalog
import refill
from store import Store

fixture.server.store = Store()
refill.settings(fixture.server.store, dict(refill.DEFAULTS, batch=1))
original = fixture.handler


def handler(req):
    if str(req.url) == fixture.siwc.RESPONSES_URL:
        body = json.loads(req.content)
        if 'content package JSON' in body['instructions']:
            fixture.CALLS['responses'] += 1
            fixture.CALLS['bodies'].append(body)
            env = json.loads(body['input'][0]['content'])
            seed = catalog.load_seed()
            c = copy.deepcopy(seed['concepts'][0])
            cid = env['ids'][0]
            c.update(id=cid, category=env['category'], order=100, prerequisites=[])
            c['lesson'].update(id=cid, category=env['category'], title='Mock refill concept')
            c['factual_review'] = dict(status='pending', reviewer=None, reviewed_at=None)
            qs = copy.deepcopy(seed['questions'][:3])
            for q in qs:
                q.update(id=cid + ':' + q['kind'] + ':v1', concept_id=cid, factual_review=dict(c['factual_review']))
            p = dict(schema_version=1, release=env['request_id'], version=1, categories=[], concepts=[c], questions=qs)
            return fixture._sse([{'type': 'response.output_text.delta', 'delta': json.dumps(p)},
                                 {'type': 'response.completed', 'response': {'usage': {'input_tokens': 10, 'output_tokens': 20, 'total_tokens': 30}}}])
    return original(req)


fixture.siwc._provider._http = lambda: httpx.Client(transport=httpx.MockTransport(handler))

if __name__ == '__main__':
    import uvicorn
    try:
        uvicorn.run(fixture.server.app, host='127.0.0.1', port=int(sys.argv[1]) if len(sys.argv) > 1 else 8797, log_level='warning')
    finally:
        testguard.assert_real_db_unchanged()
