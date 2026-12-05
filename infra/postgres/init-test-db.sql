SELECT 'CREATE DATABASE finall_test_db'
WHERE NOT EXISTS (SELECT FROM pg_database WHERE datname = 'finall_test_db')\gexec
