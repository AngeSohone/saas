-- Render: run ONCE against the managed Postgres, with the EXTERNAL connection string of its owner user:
--
--   psql "<external url>" -v account_pw="'…'" -v catalog_pw="'…'" -v inventory_pw="'…'" \
--        -v marketing_pw="'…'" -v sales_pw="'…'" -v events_pw="'…'" -v keycloak_pw="'…'" \
--        -f deploy/render/postgres-init.sql
--
-- Use a different long random password per role. One NON-superuser, NOBYPASSRLS role per service
-- (a superuser skips row-level security). Not tested on Render: if the owner is not allowed to
-- CREATE ROLE / CREATE DATABASE on your plan, create one Postgres instance per group of services instead.
CREATE ROLE account   LOGIN NOSUPERUSER NOBYPASSRLS PASSWORD :account_pw;
CREATE ROLE catalog   LOGIN NOSUPERUSER NOBYPASSRLS PASSWORD :catalog_pw;
CREATE ROLE inventory LOGIN NOSUPERUSER NOBYPASSRLS PASSWORD :inventory_pw;
CREATE ROLE marketing LOGIN NOSUPERUSER NOBYPASSRLS PASSWORD :marketing_pw;
CREATE ROLE sales     LOGIN NOSUPERUSER NOBYPASSRLS PASSWORD :sales_pw;
CREATE ROLE events    LOGIN NOSUPERUSER NOBYPASSRLS PASSWORD :events_pw;   -- shared broker database (BROKER=postgres)
CREATE ROLE keycloak  LOGIN NOSUPERUSER NOBYPASSRLS PASSWORD :keycloak_pw;

-- Postgres 16+: CREATE DATABASE ... OWNER x needs the creating user to be able to SET ROLE x.
-- The user that creates a role only gets ADMIN OPTION on it, so grant the SET option explicitly.
GRANT account   TO CURRENT_USER WITH SET TRUE;
GRANT catalog   TO CURRENT_USER WITH SET TRUE;
GRANT inventory TO CURRENT_USER WITH SET TRUE;
GRANT marketing TO CURRENT_USER WITH SET TRUE;
GRANT sales     TO CURRENT_USER WITH SET TRUE;
GRANT events    TO CURRENT_USER WITH SET TRUE;
GRANT keycloak  TO CURRENT_USER WITH SET TRUE;

CREATE DATABASE account   OWNER account;
CREATE DATABASE catalog   OWNER catalog;
CREATE DATABASE inventory OWNER inventory;
CREATE DATABASE marketing OWNER marketing;
CREATE DATABASE sales     OWNER sales;
CREATE DATABASE events    OWNER events;
CREATE DATABASE keycloak  OWNER keycloak;
