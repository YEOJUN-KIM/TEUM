"""Public source availability audit only; never changes seed review flags or uses credentials.

Run deliberately with network access. HTTP success is not factual approval. Bodies are bounded,
hashed in memory and discarded; no scraping cache or copied publisher content is written.
"""
import concurrent.futures
import hashlib
import json
import re
import urllib.error
import urllib.request
from datetime import datetime, timezone
from pathlib import Path

PROJECT = Path(__file__).resolve().parents[2]
ROOT = PROJECT / 'app' / 'seeds'  # seed data dir


def check(url):
    checked = datetime.now(timezone.utc).isoformat()
    try:
        request = urllib.request.Request(url, headers={'User-Agent': 'StudyPOC-SourceReview/1.0'})
        with urllib.request.urlopen(request, timeout=15) as response:
            body = response.read(600001)
            title = re.search(rb'<title[^>]*>(.*?)</title>', body, re.I | re.S)
            return dict(url=url, checked_at=checked, status='retrieved_not_fact_verified',
                        http_status=response.status, final_url=response.url,
                        content_type=response.headers.get('Content-Type'),
                        title=re.sub(r'\s+', ' ', title[1].decode('utf-8', errors='replace')).strip() if title else None,
                        sampled_bytes=len(body), truncated=len(body) > 600000,
                        sample_sha256=hashlib.sha256(body).hexdigest())
    except (OSError, ValueError, urllib.error.URLError) as error:
        return dict(url=url, checked_at=checked, status='retrieval_failed', error=str(error))


if __name__ == '__main__':
    p = json.loads((ROOT / 'catalog.v3.json').read_text(encoding='utf-8'))
    urls = sorted({s['url'] for c in p['concepts'][20:] for s in c['sources']})
    with concurrent.futures.ThreadPoolExecutor(max_workers=8) as pool:
        results = list(pool.map(check, urls))
    out = dict(scope='Availability and titles only; not claim-level factual review or activation authority',
               generated_at=datetime.now(timezone.utc).isoformat(), sources=results)
    (PROJECT / 'docs/phase4-source-retrieval.json').write_text(json.dumps(out, ensure_ascii=False, indent=2) + '\n', encoding='utf-8')
    print(json.dumps(dict(urls=len(results), retrieved=sum(x['status'] == 'retrieved_not_fact_verified' for x in results),
                          failed=[x['url'] for x in results if x['status'] == 'retrieval_failed'])))
