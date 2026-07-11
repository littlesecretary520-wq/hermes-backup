import json, re
from pathlib import Path

SCRIPTS = Path('C:/Users/Claw/AppData/Local/hermes/scripts')

results = {}
for f in sorted(SCRIPTS.glob('*.py')):
    name = f.name
    content = f.read_text(encoding='utf-8', errors='ignore')

    imports = re.findall(r'from config import ([^\n]+)', content)
    config_reads = []
    for imp in imports:
        config_reads.extend([x.strip() for x in imp.split(',') if x.strip()])

    local_aliases = re.findall(r'^([A-Z_]+)\s*=\s*([A-Z_]+)\s*#', content, re.MULTILINE)

    def get_basename(paths):
        out = []
        for p in paths:
            p2 = p.replace('\\', '/')
            out.append(p2.split('/')[-1])
        return sorted(set(out))

    reads = re.findall(r'(?:open|glob|Path)\s*\(\s*["\'](\S+?)\.(?:csv|json|txt)["\']', content)
    writes = re.findall(r'open\s*\(\s*["\'](\S+?)\.(?:csv|json|txt)["\']', content)

    results[name] = {
        'config_imports': sorted(set(config_reads)),
        'local_aliases': local_aliases,
        'reads': get_basename(reads),
        'writes': get_basename(writes),
    }

for name, info in sorted(results.items()):
    print(f'=== {name} ===')
    if info['config_imports']:
        print(f'  import: {info["config_imports"]}')
    if info['local_aliases']:
        print(f'  alias: {info["local_aliases"]}')
    if info['reads']:
        print(f'  reads: {info["reads"]}')
    if info['writes']:
        print(f'  writes: {info["writes"]}')
