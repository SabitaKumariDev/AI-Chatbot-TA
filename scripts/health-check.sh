#!/bin/bash

# ClassroomRAG Health Check Script
# Checks health of all services

RED='\033[0;31m'
GREEN='\033[0;32m'
YELLOW='\033[1;33m'
BLUE='\033[0;34m'
NC='\033[0m'

echo "${BLUE}========================================${NC}"
echo "${BLUE}ClassroomRAG Health Check${NC}"
echo "${BLUE}========================================${NC}"
echo ""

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

# Check Docker containers
echo "${YELLOW}Docker Container Status:${NC}"
$DOCKER_COMPOSE -f docker-compose.prod.yml --env-file .env.prod ps
echo ""

# Check Backend Health
echo "${YELLOW}Backend Health:${NC}"
if curl -sf http://localhost:8001/api/health/live > /dev/null 2>&1; then
    echo "${GREEN}✓ Backend is alive${NC}"
    
    # Get detailed health
    HEALTH_RESPONSE=$(curl -s http://localhost:8001/api/health/ready)
    echo "$HEALTH_RESPONSE" | python3 -m json.tool 2>/dev/null || echo "$HEALTH_RESPONSE"
else
    echo "${RED}✗ Backend is not responding${NC}"
fi
echo ""

# Check Frontend
echo "${YELLOW}Frontend Health:${NC}"
if curl -sf http://localhost:3000 > /dev/null 2>&1; then
    echo "${GREEN}✓ Frontend is accessible${NC}"
else
    echo "${RED}✗ Frontend is not responding${NC}"
fi
echo ""

# Check MongoDB
echo "${YELLOW}MongoDB Health:${NC}"
if $DOCKER_COMPOSE -f docker-compose.prod.yml --env-file .env.prod exec -T mongodb mongosh --quiet --eval "db.adminCommand('ping')" > /dev/null 2>&1; then
    echo "${GREEN}✓ MongoDB is healthy${NC}"
else
    echo "${RED}✗ MongoDB is not responding${NC}"
fi
echo ""

# Check Redis
echo "${YELLOW}Redis Health:${NC}"
if $DOCKER_COMPOSE -f docker-compose.prod.yml --env-file .env.prod exec -T redis redis-cli ping > /dev/null 2>&1; then
    echo "${GREEN}✓ Redis is healthy${NC}"
else
    echo "${RED}✗ Redis is not responding${NC}"
fi
echo ""

# Check Celery Worker
echo "${YELLOW}Celery Worker Health:${NC}"
CELERY_CHECK=$($DOCKER_COMPOSE -f docker-compose.prod.yml --env-file .env.prod exec -T celery_worker celery -A celery_app inspect ping 2>&1)
if echo "$CELERY_CHECK" | grep -q "pong"; then
    echo "${GREEN}✓ Celery worker is healthy${NC}"
else
    echo "${RED}✗ Celery worker is not responding${NC}"
fi
echo ""

# Check Metrics Endpoint
echo "${YELLOW}Metrics Endpoint:${NC}"
if curl -sf http://localhost:8001/api/metrics > /dev/null 2>&1; then
    echo "${GREEN}✓ Metrics endpoint is accessible${NC}"
    echo "  URL: http://localhost:8001/api/metrics"
else
    echo "${RED}✗ Metrics endpoint is not responding${NC}"
fi
echo ""

echo "${BLUE}========================================${NC}"
echo "${BLUE}Health Check Complete${NC}"
echo "${BLUE}========================================${NC}"