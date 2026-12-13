# Multi-stage Dockerfile for CogniVex (Frontend + FastAPI Backend + ProLeap Java 21 Parser)
FROM maven:3.9.9-eclipse-temurin-21 AS parser-build
WORKDIR /build/parser
COPY parser/pom.xml ./
RUN mvn -q -B dependency:go-offline
COPY parser/src ./src
RUN mvn -q -B package -DskipTests

FROM node:22-alpine AS frontend-build
WORKDIR /build/frontend
COPY frontend/package*.json ./
RUN npm ci --no-audit --no-fund
COPY frontend/ ./
RUN npm run build

FROM python:3.12-slim AS runtime
RUN apt-get update && apt-get install -y --no-install-recommends openjdk-21-jre-headless git nodejs && rm -rf /var/lib/apt/lists/*
WORKDIR /app

COPY backend/requirements.txt ./backend/requirements.txt
RUN pip install --no-cache-dir -r backend/requirements.txt

COPY backend ./backend
COPY samples ./samples
COPY --from=parser-build /build/parser/target/cognivex-cobol-parser.jar ./parser/target/cognivex-cobol-parser.jar
COPY --from=frontend-build /build/frontend/dist ./frontend/dist
COPY --from=frontend-build /build/frontend/node_modules/typescript ./frontend/node_modules/typescript

ENV APP_ENV=production
ENV APP_PORT=8000
ENV COBOL_PARSER_JAR=/app/parser/target/cognivex-cobol-parser.jar

WORKDIR /app/backend
EXPOSE 8000
CMD ["sh", "-c", "uvicorn app.main:app --host 0.0.0.0 --port ${PORT:-8000}"]
