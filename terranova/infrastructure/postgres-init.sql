-- Runs once on first start of the postgres container.
-- Creates the test database alongside the main one so pytest has a target.
CREATE DATABASE terranova_test OWNER terranova;
