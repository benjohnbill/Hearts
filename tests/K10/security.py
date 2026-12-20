def check_schema(connection):
    """Check every installed business table, including later owners and new schemas."""
    tables = connection.execute('''
        SELECT n.nspname, c.relname, c.relrowsecurity, c.relforcerowsecurity,
               pg_has_role('hearts_app', c.relowner, 'MEMBER')
        FROM pg_class c JOIN pg_namespace n ON n.oid = c.relnamespace
        WHERE c.relkind IN ('r', 'p') AND n.nspname !~ '^pg_' AND n.nspname <> 'information_schema'
    ''').fetchall()
    assert ('public', 'step_state') in {(schema, table) for schema, table, *_ in tables}
    unsafe = [f'{schema}.{table}' for schema, table, enabled, forced, owns in tables
              if not enabled or owns or (not forced and (schema, table) != ('hearts_admin', 'migrations'))]
    assert not unsafe, f'missing row security or runtime ownership: {unsafe}'
    assert connection.execute('''
        SELECT NOT rolsuper AND NOT rolbypassrls FROM pg_roles WHERE rolname = 'hearts_app'
    ''').fetchone() == (True,)
