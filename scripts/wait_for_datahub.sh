#!/bin/bash
# Wait for DataHub GMS to become healthy before starting Cascade.
# Usage: ./scripts/wait_for_datahub.sh [gms_url]

GMS_URL="${1:-http://localhost:8080}"
MAX_RETRIES=30
RETRY_DELAY=10

echo "Waiting for DataHub GMS at $GMS_URL..."

for i in $(seq 1 $MAX_RETRIES); do
    if curl -sf "$GMS_URL/health" > /dev/null 2>&1; then
        echo "DataHub GMS is healthy! (attempt $i)"
        exit 0
    fi
    echo "Attempt $i/$MAX_RETRIES - GMS not ready yet..."
    sleep $RETRY_DELAY
done

echo "ERROR: DataHub GMS did not become healthy after $MAX_RETRIES attempts."
exit 1
