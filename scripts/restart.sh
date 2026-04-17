#!/bin/bash

# ClassroomRAG Service Restart Script
# Usage: ./restart.sh [service-name]
# Example: ./restart.sh backend
# Or: ./restart.sh (restarts all services)

set -e

RED='\033[0;31m'
GREEN='\033[0;32m'
YELLOW='\033[1;33m'
NC='\033[0m'

# Check if .env.prod exists
if [ ! -f .env.prod ]; then
    echo "${RED}Error: .env.prod not found!${NC}"
    exit 1
fi

# Determine docker compose command
if docker compose version &> /dev/null 2>&1; then
    DOCKER_COMPOSE="docker compose"
else
    DOCKER_COMPOSE="docker-compose"
fi

SERVICE=${1:-"all"}

if [ "$SERVICE" = "all" ]; then
    echo "${YELLOW}Restarting all services...${NC}"
    $DOCKER_COMPOSE -f docker-compose.prod.yml --env-file .env.prod restart
    echo "${GREEN}✓ All services restarted${NC}"
else
    echo "${YELLOW}Restarting $SERVICE...${NC}"
    $DOCKER_COMPOSE -f docker-compose.prod.yml --env-file .env.prod restart $SERVICE
    echo "${GREEN}✓ $SERVICE restarted${NC}"
fi

echo ""
echo "View logs with: ./scripts/logs.sh $SERVICE"
echo "Check health with: ./scripts/health-check.sh"