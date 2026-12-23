FROM python:3.11-slim

WORKDIR /app
COPY api/ ./api/
COPY docs/ ./docs/

ENV HOST=0.0.0.0
ENV PORT=8000
ENV DB_PATH=/app/data/shop.db

EXPOSE 8000

CMD ["python3", "-m", "api.server"]
