FROM python:3.12-slim
WORKDIR /app
ENV PLAYWRIGHT_BROWSERS_PATH=/opt/browsers OPSAGENT_HOME=/data
# Playwright ships its own Node, which needs libatomic. The slim image does not have it.
RUN apt-get update && apt-get install -y --no-install-recommends libatomic1 && rm -rf /var/lib/apt/lists/*
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt && playwright install --with-deps chromium
COPY . .
RUN useradd --create-home agent && mkdir -p /data && chown agent /data
USER agent
EXPOSE 8800
# Set OPSAGENT_CONSOLE_PASSWORD when you run this, the console refuses to listen on other addresses without it.
CMD ["python", "-m", "opsagent", "serve", "--host", "0.0.0.0", "--port", "8800"]
