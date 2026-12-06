-- Older finder snapshots can contain free-text access notes. The next
-- lookup can rebuild these short-lived entries from the fields it uses.
DELETE FROM cache
WHERE key GLOB 'finder-area-*' OR key GLOB 'website-cards-*';
