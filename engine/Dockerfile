# The cleanup engine (Python). The web app in the repo root is deployed separately.
FROM python:3.12-slim
# node: syntax checks for JavaScript (and JS tests, if test execution is enabled)
RUN apt-get update && apt-get install -y --no-install-recommends nodejs && rm -rf /var/lib/apt/lists/*
RUN useradd --create-home agent
WORKDIR /app
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt
COPY cleanup_agent ./cleanup_agent
USER agent
ENV CLEANUP_DATA_DIR=/home/agent/data PYTHONUNBUFFERED=1
# Test execution stays off unless explicitly enabled: it runs uploaded code.
ENV CLEANUP_ALLOW_TEST_EXECUTION=0
EXPOSE 8000
HEALTHCHECK --interval=30s --timeout=5s --start-period=15s \
  CMD python -c "import os,urllib.request as u; u.urlopen(f'http://127.0.0.1:{os.environ.get(\"PORT\", 8000)}/api/health', timeout=4)"
# Hosting platforms such as Render pass the port in $PORT (read by the app; default 8000).
CMD ["python", "-m", "cleanup_agent", "--host", "0.0.0.0"]
