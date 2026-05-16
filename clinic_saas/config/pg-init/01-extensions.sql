-- ============================================================
-- PostgreSQL initialization script
-- Dijalankan saat container DB pertama kali dibuat
-- ============================================================

-- Enable pg_stat_statements untuk query monitoring
CREATE EXTENSION IF NOT EXISTS pg_stat_statements;

-- Enable unaccent untuk search teks tanpa aksen (berguna untuk nama pasien)
CREATE EXTENSION IF NOT EXISTS unaccent;

-- Enable pg_trgm untuk fuzzy search nama pasien
CREATE EXTENSION IF NOT EXISTS pg_trgm;
