# --- STEP 1: Build the React Frontend ---
FROM node:18 AS build-stage
WORKDIR /app/client
COPY client/package*.json ./
RUN npm install
COPY client/ ./
RUN npm run build

# --- STEP 2: Build the Python Backend ---
FROM python:3.11-slim

# Install Poppler (System dependency for Linux)
RUN apt-get update && apt-get install -y \
    poppler-utils \
    && rm -rf /var/lib/apt/lists/*

WORKDIR /app

# Copy requirements and install
COPY server/requirements.txt ./
RUN pip install --no-cache-dir -r requirements.txt

# Copy the server code
COPY server/ ./

# Copy the React build from the build-stage into the static folder
COPY --from=build-stage /app/server/static ./static

# Expose the port Railway uses
EXPOSE 8000

# Start the server
CMD ["uvicorn", "api:app", "--host", "0.0.0.0", "--port", "8000"]