# MedMinder container — runs the ADK web UI on :8080.
# Build:  docker build -t medminder .
# Run:    docker run --rm -p 8080:8080 -e GEMINI_API_KEY=your-key medminder
FROM python:3.12-slim

# Keep Python lean and unbuffered for clean container logs.
ENV PYTHONUNBUFFERED=1 \
    PYTHONDONTWRITEBYTECODE=1 \
    GOOGLE_GENAI_USE_VERTEXAI=FALSE

WORKDIR /app

# Install deps first for better layer caching.
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt

# App code.
COPY . .

EXPOSE 8080

# GEMINI_API_KEY must be supplied at runtime (never baked into the image).
# `adk web` serves the medminder_agent package discovered in the working directory.
CMD ["adk", "web", ".", "--host", "0.0.0.0", "--port", "8080"]
