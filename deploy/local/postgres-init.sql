-- One database and one NON-superuser role per service (superusers bypass row-level security).
-- Local development only: passwords equal the role names.
CREATE ROLE account   LOGIN NOSUPERUSER NOBYPASSRLS PASSWORD 'account';
CREATE ROLE catalog   LOGIN NOSUPERUSER NOBYPASSRLS PASSWORD 'catalog';
CREATE ROLE inventory LOGIN NOSUPERUSER NOBYPASSRLS PASSWORD 'inventory';
CREATE ROLE marketing LOGIN NOSUPERUSER NOBYPASSRLS PASSWORD 'marketing';
CREATE ROLE sales     LOGIN NOSUPERUSER NOBYPASSRLS PASSWORD 'sales';
CREATE DATABASE account   OWNER account;
CREATE DATABASE catalog   OWNER catalog;
CREATE DATABASE inventory OWNER inventory;
CREATE DATABASE marketing OWNER marketing;
CREATE DATABASE sales     OWNER sales;

-- Shared by every service when BROKER=postgres (events travel through broker_* tables instead of RabbitMQ).
-- Holds nothing else. Not used with the default BROKER=rabbitmq.
CREATE ROLE events LOGIN NOSUPERUSER NOBYPASSRLS PASSWORD 'events';
CREATE DATABASE events OWNER events;
