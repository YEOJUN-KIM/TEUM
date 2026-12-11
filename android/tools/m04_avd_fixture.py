"""Writes the synthetic PC ZIPs + their learner-state JSON for the AVD run into android/out/m04avd (never the real DB)."""
import json
import shutil
import sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parent))
import m04_fixtures as f  # noqa: E402

out = f.ANDROID / 'out' / 'm04avd'
shutil.rmtree(out, ignore_errors=True)
out.mkdir(parents=True)
real = f.real_db_stat()
pc = f.build_pc(out / 'pc')
(out / 'pc109.zip').write_bytes(pc['zip109'])
(out / 'pc128.zip').write_bytes(pc['zip128'])
(out / 'state109.json').write_text(json.dumps(pc['state109'], sort_keys=True, ensure_ascii=False), encoding='utf-8')
(out / 'state128.json').write_text(json.dumps(pc['state128'], sort_keys=True, ensure_ascii=False), encoding='utf-8')
(out / 'meta.json').write_text(json.dumps({'base': pc['base'], 'practice_ids': pc['practice_ids']}), encoding='utf-8')
# hostile files for the picker
import io, os, zipfile
good = zipfile.ZipFile(io.BytesIO(pc['zip109']))
flip = bytearray(pc['zip109']); mid = len(flip) // 2
for i in range(mid, mid + 64):
    flip[i] ^= 0xFF
(out / 'corrupt.zip').write_bytes(bytes(flip))
buf = io.BytesIO()
with zipfile.ZipFile(buf, 'w', zipfile.ZIP_DEFLATED) as z:
    z.writestr(zipfile.ZipInfo('../../evil.json', (2026, 12, 10, 0, 0, 0)), b'{}')
    for nm in ('manifest.json', 'data.json'):
        z.writestr(nm, good.read(nm))
(out / 'traversal.zip').write_bytes(buf.getvalue())
(out / 'notzip.zip').write_bytes(b'this is not a zip file at all\n' * 10)
(out / 'oversize.zip').write_bytes(b'PK\x03\x04' + b'\0' * (21 * 1024 * 1024))
print('real db stat unchanged:', f.real_db_stat() == real)
print(sorted(p.name for p in out.iterdir() if p.is_file()))
