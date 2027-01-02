FROM python:3.13.5-slim
ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1 UV_PYTHON_DOWNLOADS=never
WORKDIR /app/backend
COPY backend/pyproject.toml backend/uv.lock ./
RUN pip install --no-cache-dir uv==0.14.0 && uv sync --locked --no-dev --no-cache
COPY .tools/potion-bf8b056651a2c21b8d2565580b8569da283cab23 /app/.tools/potion-bf8b056651a2c21b8d2565580b8569da283cab23
COPY backend/*.py backend/business.yaml ./
COPY evaluation/*.json /app/evaluation/
USER 10001:10001
CMD [".venv/bin/python", "-m", "uvicorn", "main:app", "--host", "0.0.0.0", "--port", "8000", "--no-access-log"]

