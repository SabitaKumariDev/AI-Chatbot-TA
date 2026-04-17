#!/bin/bash

# ClassroomRAG Logs Viewer Script
# Usage: ./logs.sh [service-name] [lines]
# Example: ./logs.sh backend 100
# Or: ./logs.sh (shows all services)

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

SERVICE=${1:-""}
LINES=${2:-100}

if [ -z "$SERVICE" ]; then
    echo "${GREEN}Showing logs for all services (last $LINES lines)${NC}"
    echo "${YELLOW}Press Ctrl+C to stop following logs${NC}"
    echo ""
    $DOCKER_COMPOSE -f docker-compose.prod.yml --env-file .env.prod logs -f --tail=$LINES
else
    echo "${GREEN}Showing logs for $SERVICE (last $LINES lines)${NC}"
    echo "${YELLOW}Press Ctrl+C to stop following logs${NC}"
    echo ""
    $DOCKER_COMPOSE -f docker-compose.prod.yml --env-file .env.prod logs -f --tail=$LINES $SERVICE
fi