"""Static audit of the built debug/release APKs (read-only; no signing material involved).
usage: python -I apk_audit.py <apk> {debug|release}
Release must contain NO regression host/adapter and no INTERNET permission; debug may contain them but only non-exported.
Exit code 0 = all checks pass.
"""
import io
import re
import subprocess
import sys
import zipfile
from pathlib import Path

apk, kind = sys.argv[1], sys.argv[2]
BT = Path.home() / 'AppData/Local/Android/Sdk/build-tools/37.0.0'
z = zipfile.ZipFile(apk)
names = z.namelist()
fails = []


def check(ok, msg):
    print(('PASS ' if ok else 'FAIL ') + msg)
    if not ok:
        fails.append(msg)


tree = subprocess.run([str(BT / 'aapt2.exe'), 'dump', 'xmltree', '--file', 'AndroidManifest.xml', apk],
                      capture_output=True, text=True, encoding='utf-8', errors='replace').stdout
perm = subprocess.run([str(BT / 'aapt2.exe'), 'dump', 'permissions', apk], capture_output=True, text=True,
                      encoding='utf-8', errors='replace').stdout
# ST-M05-G: INTERNET is the ONLY permission (native GeminiHttp); everything else stays closed
perms = set(re.findall(r'E: uses-permission.*?name\([^)]*\)="([^"]+)"', tree, flags=re.S))
check(perms == {'android.permission.INTERNET'}, 'ST-M05-G: INTERNET is the only declared permission (%s)' % sorted(perms))
check('allowBackup' in tree and re.search(r'allowBackup.*=false', tree) is not None, 'allowBackup=false')
check('usesCleartextTraffic' in tree and re.search(r'usesCleartextTraffic.*=false', tree) is not None, 'cleartext=false')
acts = re.findall(r'E: activity.*?(?=E: activity|\Z)', tree, flags=re.S)
exported = {re.search(r'name\(.*?\)="([^"]+)"', a).group(1): ('exported' in a and 'exported(0x01010010)=true' in a) for a in acts}
print('activities (exported?):', exported)
check(exported.get('dev.studypoc.m01.StudyActivity') is True and 'StudyActivity' in tree, 'StudyActivity is the exported launcher')
main_blocks = [a for a in acts if 'MainActivity' in a]
if kind == 'release':
    check(not main_blocks, 'release: regression MainActivity absent from manifest')
else:
    check(len(main_blocks) == 1 and 'permission' in main_blocks[0] and 'android.permission.DUMP' in main_blocks[0]
          and 'LAUNCHER' not in main_blocks[0], 'debug: MainActivity gated by android.permission.DUMP, not a launcher')
check('E: service' not in tree and 'E: receiver' not in tree and 'E: provider' not in tree, 'no service/receiver/provider')
dbg = 'debuggable(0x0101000f)=true' in tree
check(dbg == (kind == 'debug'), f'debuggable flag == {kind=='debug'}')

# python sources (Chaquopy packs them into assets/chaquopy/*.imy zip archives)
py = []
for n in names:
    if n.startswith('assets/chaquopy/') and n.endswith('.imy'):
        try:
            zi = zipfile.ZipFile(io.BytesIO(z.read(n)))
            py += [n.split('/')[-1] + ':' + x for x in zi.namelist()]
        except Exception as e:
            print('imy open failed', n, e)
for n in names:
    if n.startswith('assets/chaquopy/') and not n.endswith('.imy'):
        py.append(n)
has_adapter = any('m01_adapter' in x for x in py)
has_bridge = any('m02_bridge' in x for x in py)
dex = b''.join(z.read(n) for n in names if re.match(r'classes\d*\.dex$', n))
has_main = b'dev/studypoc/m01/MainActivity' in dex
check(has_bridge, 'm02_bridge packaged')
check(any('m04_backup' in x for x in py) and any('backup.py' in x for x in py) and any('portable.py' in x for x in py), 'ST-M04: m04_backup + reused backup/portable packaged')
check(b'ACTION_OPEN_DOCUMENT' in dex.replace(b'android.intent.action.', b'') or b'android.intent.action.OPEN_DOCUMENT' in dex, 'ST-M04: SAF open-document used')
check(b'MANAGE_EXTERNAL_STORAGE' not in dex and 'READ_EXTERNAL_STORAGE' not in tree and 'WRITE_EXTERNAL_STORAGE' not in tree
      and 'MANAGE_EXTERNAL_STORAGE' not in tree and 'READ_MEDIA' not in tree, 'ST-M04: no broad storage permission')
check(tree.count('E: uses-permission') == 1, 'ST-M05-G: exactly one uses-permission element (INTERNET)')
check(b'generativelanguage.googleapis.com' in dex and b'x-goog-api-key' in dex, 'ST-M05-G: fixed Gemini endpoint + x-goog-api-key header in the native client')
check(b'v1beta/models/gemini-3.5-flash-lite:generateContent' in dex, 'ST-M05-G: stable Flash-Lite model id (no paid fallback model strings)')
check(not re.search(rb'gemini-[0-9.]+-(pro|flash)(?!-lite)', dex) and b'googleSearch' not in dex and b'google_search' not in dex, 'ST-M05-G: no Pro/Flash fallback model, no grounding/search tool')
check(b'AndroidKeyStore' in dex and b'AES/GCM/NoPadding' in dex, 'ST-M05-G: Keystore-backed AES-GCM key storage present')
check(not re.search(rb'AIza[0-9A-Za-z_\-]{20,}', dex + b''.join(z.read(n) for n in names if n.startswith('assets/www/'))), 'ST-M05-G: no API-key-like string in dex/web assets')
check(any('m05_gemini' in x for x in py), 'ST-M05-G: m05_gemini packaged')
check((b'Ldev/studypoc/m01/GeminiDebugTransport;' in dex) == (kind == 'debug'), 'ST-M05-G: mock transport class only in the debug APK')
check(re.search(r'allowBackup.*=false', tree) is not None and 'dataExtractionRules' in tree, 'ST-M05-G: backup/extraction rules kept')
if kind == 'release':
    check(not has_adapter, 'release: m01_adapter.py NOT packaged')
    check(not has_main, 'release: MainActivity class NOT in dex')
    check(b'm01_adapter' not in dex and b':m01test' not in dex, 'release: no m01 adapter/process references in dex')
    check(not any('m01_adapter' in n for n in names), 'release: no m01_adapter anywhere in APK entries')
else:
    check(has_adapter and has_main, 'debug: regression host present (debug-only)')
# every reused-module import that names another app/*.py module must be packaged (a missing one only fails at run time)
app_dir = Path(__file__).resolve().parents[2] / 'app'
local = {f.stem for f in app_dir.glob('*.py')}
packaged = {x.split(':')[-1].rsplit('/', 1)[-1].rsplit('.', 1)[0] for x in py if x.endswith(('.py', '.pyc')) and '/' not in x.split(':')[-1]}
need = set()
for stem in packaged & local:
    src = (app_dir / (stem + '.py')).read_text(encoding='utf-8')
    for m in re.finditer(r'^\s*(?:from|import)\s+(\w+)', src, re.M):
        if m.group(1) in local and not (stem == 'tutor' and m.group(1) == 'siwc'):   # tutor.Tutor.ask's lazy `import siwc` (ChatGPT auth) is never reached on Android
            need.add(m.group(1))
check(need <= packaged, 'every imported app module is packaged (missing: %s)' % sorted(need - packaged))
# ST-M05-G-TUTOR: tutor.py is packaged for its prompt/bounded context/sanitize/thread cache; the ChatGPT auth stack must NOT be, and nothing may call Tutor.ask
check('tutor' in packaged and 'siwc' not in packaged and 'server' not in packaged, 'ST-M05-G-TUTOR: tutor.py packaged; siwc.py (ChatGPT auth) and server.py NOT packaged')
py_src = Path(__file__).resolve().parents[1] / 'app/src/main/python'
check(not any(re.search(r'\.ask\(|get_provider|import siwc|siwc\.', f.read_text(encoding='utf-8')) for f in py_src.glob('*.py')), 'ST-M05-G-TUTOR: android python never calls Tutor.ask / siwc')
check(b'/api/tutor/ask' in dex and b'/api/tutor/status' in dex, 'ST-M05-G-TUTOR: native tutor host actions present')
www = sorted(n for n in names if n.startswith('assets/www/'))
print('www:', www)
check(all(re.match(r'assets/www/(index\.html|static/[\w\-]+\.(js|css))$', n) for n in www), 'www assets are only index.html + static js/css')
check(not any(n.endswith(('.sqlite3', '.db', '.sqlite')) for n in names), 'no database files packaged')
check(not any(re.search(r'(keystore|\.jks|\.pem|secret|token)', n, re.I) for n in names if n != 'assets/chaquopy/cacert.pem'),
      'no key/secret-like entries (Chaquopy public CA bundle cacert.pem excepted)')
print('RESULT', 'FAIL' if fails else 'PASS', fails)
sys.exit(1 if fails else 0)
