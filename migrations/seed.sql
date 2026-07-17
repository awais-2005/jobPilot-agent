INSERT OR IGNORE INTO config (key, value) VALUES ('daily_application_cap', '10');
INSERT OR IGNORE INTO config (key, value) VALUES ('daily_email_cap', '5');
INSERT OR IGNORE INTO config (key, value) VALUES ('match_score_threshold', '65');
INSERT OR IGNORE INTO config (key, value) VALUES ('enabled_sources', '["adzuna","jooble","serpapi","remoteok","remotive","arbeitnow","himalayas","jobicy","theirstack"]');
INSERT OR IGNORE INTO config (key, value) VALUES ('paused', 'false');

-- Store active_resume_docx_key as an empty string until a resume is uploaded.
-- storage.d1_client.get_settings() exposes that empty value as null/None.
INSERT OR IGNORE INTO config (key, value) VALUES ('active_resume_docx_key', '');
