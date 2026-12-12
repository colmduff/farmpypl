-- db: nfs.db
-- One NFS figure, read by its label, for one source, farm system and year.
--
-- Params:  :source     e.g. 'NFS2025' (constants.NFS_SOURCE)
--          :category   NFS system name, e.g. 'Dairying' (constants.NFS_SYSTEM)
--          :year       e.g. 2025
--          :section    e.g. 'DIRECT COSTS (€)'
--          :line_item  e.g. 'Purchased Concentrates'
-- Returns: one row, or none if the label is wrong.
--
-- breakdown = 'system' matters: only tables 8A-8E break down by system. The
-- regional tables (14A-14E) are all farms, not dairy.
-- source_id matters once two reports cover the same year with the same labels
-- (the final NFS 2025 will repeat the preliminary one's): without it, 2 rows.
SELECT value
FROM observations
WHERE source_id = :source
  AND breakdown = 'system'
  AND category = :category
  AND year = :year
  AND section = :section
  AND line_item = :line_item
  AND is_metadata = 0;
