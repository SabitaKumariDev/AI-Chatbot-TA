#!/bin/bash

# ClassroomRAG Production Deployment Script
# This script performs first-time deployment or full redeployment

set -e  # Exit on error

RED='\033[0;31m'
GREEN='\033[0;32m'
YELLOW='\033[1;33m'
NC='\033[0m' # No Color

echo "${GREEN}========================================${NC}"
echo "${GREEN}ClassroomRAG Production Deployment${NC}"
echo "${GREEN}========================================${NC}"
echo ""

# Check if .env.prod exists
if [ ! -f .env.prod ]; then
    echo "${RED}Error: .env.prod not found!${NC}"
    echo "${YELLOW}Please copy .env.prod.example to .env.prod and configure it.${NC}"
    echo "  cp .env.prod.example .env.prod"
    echo "  nano .env.prod"
    exit 1
fi

# Check if Docker is installed
if ! command -v docker &> /dev/null; then
    echo "${RED}Error: Docker is not installed${NC}"
    exit 1
fi

# Check if Docker Compose is installed
if ! command -v docker-compose &> /dev/null && ! docker compose version &> /dev/null; then
    echo "${RED}Error: Docker Compose is not installed${NC}"
    exit 1
fi

# Determine docker compose command
if docker compose version &> /dev/null; then
    DOCKER_COMPOSE="docker compose"
else
    DOCKER_COMPOSE="docker-compose"
fi

echo "${YELLOW}Step 1: Stopping existing containers (if any)...${NC}"
$DOCKER_COMPOSE -f docker-compose.prod.yml --env-file .env.prod down || true
echo "${GREEN}✓ Stopped${NC}"
echo ""

echo "${YELLOW}Step 2: Building Docker images...${NC}"
$DOCKER_COMPOSE -f docker-compose.prod.yml --env-file .env.prod build --no-cache
echo "${GREEN}✓ Built${NC}"
echo ""

echo "${YELLOW}Step 3: Starting services...${NC}"
$DOCKER_COMPOSE -f docker-compose.prod.yml --env-file .env.prod up -d
echo "${GREEN}✓ Started${NC}"
echo ""

echo "${YELLOW}Step 4: Waiting for services to be healthy...${NC}"
sleep 10

# Wait for backend health check
echo "Checking backend health..."
for i in {1..30}; do
    if curl -sf http://localhost:8001/api/health/live > /dev/null 2>&1; then
        echo "${GREEN}✓ Backend is healthy${NC}"
        break
    fi
    if [ $i -eq 30 ]; then
        echo "${RED}✗ Backend health check timeout${NC}"
        echo "Check logs with: ./scripts/logs.sh backend"
        exit 1
    fi
    echo "Waiting... ($i/30)"
    sleep 2
done

echo ""
echo "${YELLOW}Step 5: Running database seed (if needed)...${NC}"
$DOCKER_COMPOSE -f docker-compose.prod.yml --env-file .env.prod exec -T backend python seed.py || true
echo "${GREEN}✓ Seed complete${NC}"
echo ""

echo "${GREEN}========================================${NC}"
echo "${GREEN}Deployment Complete! 🎉${NC}"
echo "${GREEN}========================================${NC}"
echo ""
echo "Services:"
echo "  Frontend:    http://localhost:3000"
echo "  Backend API: http://localhost:8001"
echo "  API Docs:    http://localhost:8001/docs"
echo "  Metrics:     http://localhost:8001/api/metrics"
echo ""
echo "Useful commands:"
echo "  View status:  ./scripts/health-check.sh"
echo "  View logs:    ./scripts/logs.sh [service]"
echo "  Restart:      ./scripts/restart.sh [service]"
echo "  Stop all:     $DOCKER_COMPOSE -f docker-compose.prod.yml --env-file .env.prod down"
echo ""