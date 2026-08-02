FROM python:3.12-slim

WORKDIR /app

# Install system deps for acryl-datahub
RUN apt-get update && apt-get install -y --no-install-recommends \
    gcc \
    && rm -rf /var/lib/apt/lists/*

# Copy project files
COPY pyproject.toml ./
COPY cascade/ ./cascade/
COPY examples/ ./examples/

# Install the package
RUN python -m pip install --no-cache-dir .

# Entry point
ENTRYPOINT ["python", "-m", "cascade"]
