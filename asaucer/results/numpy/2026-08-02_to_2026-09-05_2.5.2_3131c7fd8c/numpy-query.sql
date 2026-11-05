SELECT
  DATE(timestamp, 'UTC') AS day,
  COALESCE(file.version, 'unknown') AS package_version,
  COUNT(*) AS downloads
FROM `bigquery-public-data.pypi.file_downloads`
WHERE timestamp >= TIMESTAMP(@start_date)
  AND timestamp < TIMESTAMP(DATE_ADD(@end_date, INTERVAL 1 DAY))
  AND project = @package
  AND file.project = @package
  AND REGEXP_CONTAINS(LOWER(file.filename), r'\.(whl|tar\.gz|zip)$')
GROUP BY day, package_version
ORDER BY day, package_version
