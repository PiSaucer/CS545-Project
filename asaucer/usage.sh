#!/usr/bin/env bash
# usage.sh
# Usage script for BigQuery data usage

# Load environment variables from .env file if it exists
ENV_FILE="$(dirname "$0")/.env"
if [[ -f "$ENV_FILE" ]]; then
  set -a
  source "$ENV_FILE"
  set +a
fi

# Check if GCLOUD_PROJECT_ID is set
: "${GCLOUD_PROJECT_ID:?Set GCLOUD_PROJECT_ID in your environment, for example: export GCLOUD_PROJECT_ID=your-project-id}"

# Query BigQuery for usage statistics
bq query \
  --project_id="$GCLOUD_PROJECT_ID" \
  --location=US \
  --use_legacy_sql=false <<SQL
WITH usage AS (
  SELECT COALESCE(SUM(total_bytes_billed), 0) AS bytes_used
  FROM \`$GCLOUD_PROJECT_ID.region-us.INFORMATION_SCHEMA.JOBS_BY_PROJECT\`
  WHERE creation_time >= TIMESTAMP(
    DATE_TRUNC(CURRENT_DATE("America/Los_Angeles"), MONTH),
    "America/Los_Angeles"
  )
    AND job_type = "QUERY"
    AND state = "DONE"
    AND error_result IS NULL
    AND (statement_type IS NULL OR statement_type != "SCRIPT")
)
SELECT
  ROUND(bytes_used / POW(1024, 3), 2) AS used_GiB,
  ROUND(GREATEST(0, POW(1024, 4) - bytes_used) / POW(1024, 3), 2) AS remaining_GiB,
  ROUND(100 * bytes_used / POW(1024, 4), 2) AS percent_used
FROM usage;
SQL
