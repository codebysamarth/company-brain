# Production container definition for Enterprise RAG Pipeline
FROM python:3.13-slim

WORKDIR /app

# Install system dependencies
RUN apt-get update && apt-get install -y --no-install-recommends \
    build-essential \
    curl \
    libgl1 \
    libglib2.0-0 \
    libgomp1 \
    && rm -rf /var/lib/apt/lists/*

# CPU-only torch first: sentence-transformers would otherwise pull the CUDA build and ~4 GB of nvidia wheels
# (BUG-004). Same version as the dev venv.
RUN pip install --no-cache-dir torch==2.14.0 --index-url https://download.pytorch.org/whl/cpu

# Install python dependencies
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt

# RapidOCR downloads its ONNX models on first use; fetch them into the image so workers start ready
RUN python -c "from rapidocr import RapidOCR; RapidOCR()"

# Copy application source code
COPY . .

# Expose FastAPI service port
EXPOSE 8000

# Default command: run FastAPI application via Uvicorn
CMD ["uvicorn", "src.rag.api.app:app", "--host", "0.0.0.0", "--port", "8000"]
