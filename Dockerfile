FROM python:3.12-slim
WORKDIR /app
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt
COPY . .
ENV PORT=8000 TWIGGY_DB=/app/var/twiggy.sqlite3
EXPOSE 8000
CMD ["sh","-c","INTERNAL_MCP_URL=http://127.0.0.1:$PORT/mcp uvicorn twiggy.main:app --host 0.0.0.0 --port $PORT"]
