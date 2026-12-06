-- Remove finder content from every previously released key format.
DELETE FROM cache
WHERE key GLOB 'finder-area*:*' OR key GLOB 'finder-label:*'
   OR key GLOB 'website-cards*:*' OR key GLOB 'failure:website-cards*:*';

DELETE FROM leases WHERE key GLOB 'website-cards*:*';
