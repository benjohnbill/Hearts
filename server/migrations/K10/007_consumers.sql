-- Cluster-wide only. Never adopt pre-existing principals or grant these
-- capabilities to hearts_app. Provision separate service logins outside K10.
CREATE ROLE hearts_reconciler NOLOGIN NOSUPERUSER NOBYPASSRLS;
CREATE ROLE hearts_presenter NOLOGIN NOSUPERUSER NOBYPASSRLS;
GRANT hearts_app TO hearts_reconciler, hearts_presenter;
