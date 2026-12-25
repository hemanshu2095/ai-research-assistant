# Builds the React app, then serves it and the API from one Python container.
FROM node:22-slim AS frontend
WORKDIR /frontend
COPY frontend/package.json frontend/package-lock.json ./
RUN npm ci
COPY frontend/ ./
RUN npm run build

FROM python:3.13-slim
ENV PYTHONUNBUFFERED=1 HOST=0.0.0.0
WORKDIR /srv/backend
COPY backend/requirements.txt ./
RUN pip install --no-cache-dir -r requirements.txt
COPY backend/app ./app
COPY --from=frontend /frontend/dist /srv/frontend/dist
RUN useradd --no-create-home app
USER app
EXPOSE 8000
CMD ["python", "-m", "app"]
