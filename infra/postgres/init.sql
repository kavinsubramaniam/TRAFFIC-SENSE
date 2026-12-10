-- Runs once, when the Postgres volume is first created (docker-entrypoint-initdb.d).
-- One database per service: services never share tables.
SELECT 'CREATE DATABASE user_service_db'
WHERE NOT EXISTS (SELECT FROM pg_database WHERE datname = 'user_service_db')\gexec

SELECT 'CREATE DATABASE challan_service_db'
WHERE NOT EXISTS (SELECT FROM pg_database WHERE datname = 'challan_service_db')\gexec

SELECT 'CREATE DATABASE inference_db'
WHERE NOT EXISTS (SELECT FROM pg_database WHERE datname = 'inference_db')\gexec
