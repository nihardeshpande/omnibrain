FROM python:3.12-slim

WORKDIR /app

# Install deps
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt

# Copy code
COPY . .

# Expose FastAPI port
EXPOSE 8000

# Entry point
CMD ["uvicorn", "omnibrain.main:app", "--host", "0.0.0.0", "--port", "8000"]