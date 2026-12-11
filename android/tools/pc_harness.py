"""PC side of ST-M01. usage: pc_harness.py seed|import|state <root> [zip]. Run with android/.venv python."""
import json
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path[:0] = [str(HERE.parent.parent / 'app'), str(HERE.parent / 'app/src/debug/python'), str(HERE.parent / 'app/src/main/python')]
import m01_adapter as m  # noqa: E402

cmd, root = sys.argv[1], sys.argv[2]
if cmd == 'seed':
    r = m.run_pc_seed(root, sys.argv[3])
elif cmd == 'import':
    r = m.run_pc_import(root, sys.argv[3])
elif cmd == 'state':
    r = m.state(m._store(root))
print(json.dumps(r, ensure_ascii=False, indent=1))
