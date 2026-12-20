"""Resolve both scopes from K04 and the provider, never from an H01/H02 payload."""
from dataclasses import dataclass
from datetime import datetime

from server.access import grants
from server.access.authority import covered


@dataclass(frozen=True)
class Access:
    source: str
    operation: str
    authority: dict
    until: datetime

    @property
    def terms(self):
        return self.authority['grants'][0]


def resolve(registry, tx, device, credentials, generation):
    cloud = grants.current(tx, generation, device=device)
    if cloud['operation'] != 'aws' or not cloud['parent_id'] or cloud['dependencies']:
        raise PermissionError
    origin = grants.current(tx, cloud['parent_id'], device=device)
    op = origin['operation']
    if op not in ('headers', 'body', 'calendar'):
        raise PermissionError
    scope = tx.scope
    source = origin['source_ref']
    # An alternate source adapter may supply a trusted field resolver. C01
    # installs its own immutable bindings indexed by collection generation.
    resolver = registry.policies.get('evidence_resource')
    if resolver:
        allowed = resolver(tx, origin)
    else:
        binding = registry.policies['google_read'].bindings.get(origin['grant_id'])
        if not binding or (binding.owner, binding.account, binding.agent, binding.source,
                           binding.operation, binding.purpose) != (
                scope.owner_id, scope.account_id, scope.agent_id, source, op, origin['grant']['purpose']):
            raise PermissionError
        allowed = binding.fields
    fields = cloud['grant']['allowed_fields']
    if not covered(allowed, fields):
        raise PermissionError
    use = dict(credentials=credentials, source_ref=source, data_type=origin['data_type'],
               purpose=origin['grant']['purpose'], fields=fields,
               resource_fields={(scope.owner_id, scope.account_id, source): allowed})
    check = registry.policies['authority']
    check(tx, device, origin['grant_id'], operation=op, channel='oauth',
          destination='google', recipient=scope.agent_id, **use)
    authority = check(tx, device, generation, operation='aws', channel='internal',
                      destination='aws', recipient='hearts', **use)
    if authority['parent_id'] != origin['grant_id']:
        raise PermissionError
    session_end, = tx.connection.execute(
        'SELECT expires_at FROM access_device WHERE device_id = %s', (device,)).fetchone()
    until = min(session_end, *(datetime.fromisoformat(g['grant']['valid_until']) for g in (origin, cloud)))
    return Access(source, op, authority, until)
