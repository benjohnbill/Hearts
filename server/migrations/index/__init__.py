"""Each feature owns a JSON manifest: depends_on lists IDs, files lists SQL in order."""
import hashlib
import json
from graphlib import TopologicalSorter
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def plan(root=ROOT):
    manifests = {file.parent.name: json.loads(file.read_text())
                 for file in sorted(root.glob('*/manifest'))}
    dependencies = {name: item['depends_on'] for name, item in manifests.items()}
    missing = {name for parents in dependencies.values() for name in parents} - manifests.keys()
    if missing:
        raise ValueError(f'missing migration owners: {sorted(missing)}')
    order = TopologicalSorter(dependencies)
    return [root / name / sql for name in order.static_order() for sql in manifests[name]['files']]


def migrate(db, root=ROOT):
    """Apply new migrations exactly once; changing an installed file requires a new migration."""
    files = plan(root)
    with db.transaction():
        db.execute("SELECT pg_advisory_xact_lock(hashtext('hearts.migrations'))")
        db.execute("""
            CREATE SCHEMA IF NOT EXISTS hearts_admin;
            CREATE TABLE IF NOT EXISTS hearts_admin.migrations (
                name text PRIMARY KEY, digest text NOT NULL
            );
            ALTER TABLE hearts_admin.migrations ENABLE ROW LEVEL SECURITY;
        """)
        installed = dict(db.execute('SELECT name, digest FROM hearts_admin.migrations'))
        for path in files:
            name = str(path.relative_to(root))
            content = path.read_bytes()
            digest = hashlib.sha256(content).hexdigest()
            if name in installed:
                if installed[name] != digest:
                    raise ValueError(f'installed migration changed: {name}')
                continue
            db.execute(content.decode())
            db.execute('INSERT INTO hearts_admin.migrations VALUES (%s, %s)', (name, digest))
