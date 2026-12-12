-- db: nfs.db
-- One measure from the NFS Dairy Factsheet thirds: Top, Middle, Bottom, Average.
--
-- Params:  :source     e.g. 'NFS2024D' (constants.NFS_TERCILE_SOURCE)
--          :line_item  e.g. 'Stocking Rate'
--          :unit       e.g. 'cows per hectare'
-- Returns: four rows (band, value), or none if the label or unit is wrong.
--
-- unit matters: 'Concentrates fed' appears twice, in kg per cow and in kg per
-- litre. The label alone returns eight rows.
SELECT category AS band, value
FROM observations
WHERE source_id = :source
  AND breakdown = 'tercile'
  AND line_item = :line_item
  AND unit = :unit
  AND is_metadata = 0;
