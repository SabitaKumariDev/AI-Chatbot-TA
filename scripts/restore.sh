#!/bin/bash

# ClassroomRAG Restore Script
# Restores MongoDB and ChromaDB data from backup

set -e

RED='\033[0;31m'
GREEN='\033[0;32m'
YELLOW='\033[1;33m'
NC='\033[0m'

BACKUP_PATH=$1
RESTORE_TYPE=${2:-"all"}  # all, mongodb, or chroma

if [ -z "$BACKUP_PATH" ]; then
    echo "${RED}Error: Backup path required${NC}"
    echo "Usage: ./restore.sh <backup-path> [all|mongodb|chroma]"
    echo "Example: ./restore.sh ./backups/20250108_143022"
    exit 1
fi

if [ ! -d "$BACKUP_PATH" ]; then
    echo "${RED}Error: Backup path does not exist: $BACKUP_PATH${NC}"
    exit 1
fi

echo "${YELLOW}========================================${NC}"
echo "${YELLOW}ClassroomRAG Restore${NC}"
echo "${YELLOW}========================================${NC}"
echo ""
echo "${RED}WARNING: This will overwrite existing data!${NC}"
echo "Backup path: $BACKUP_PATH"
echo "Restore type: $RESTORE_TYPE"
echo ""
read -p "Are you sure you want to continue? (yes/no): " -r
if [[ ! $REPLY =~ ^[Yy][Ee][Ss]$ ]]; then
    echo "Restore cancelled."
    exit 0
fi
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

# Restore MongoDB
if [ "$RESTORE_TYPE" = "all" ] || [ "$RESTORE_TYPE" = "mongodb" ]; then
    echo "${YELLOW}Restoring MongoDB...${NC}"
    
    if [ ! -f "$BACKUP_PATH/mongodb/dump.archive.gz" ]; then
        echo "${RED}✗ MongoDB backup not found in $BACKUP_PATH/mongodb/${NC}"
        exit 1
    fi
    
    cat "$BACKUP_PATH/mongodb/dump.archive.gz" | \
        $DOCKER_COMPOSE -f docker-compose.prod.yml --env-file .env.prod exec -T mongodb \
        mongorestore --archive --gzip --drop
    
    if [ $? -eq 0 ]; then
        echo "${GREEN}✓ MongoDB restore complete${NC}"
    else
        echo "${RED}✗ MongoDB restore failed${NC}"
        exit 1
    fi
    echo ""
fi

# Restore ChromaDB
if [ "$RESTORE_TYPE" = "all" ] || [ "$RESTORE_TYPE" = "chroma" ]; then
    echo "${YELLOW}Restoring ChromaDB vector store...${NC}"
    
    if [ ! -f "$BACKUP_PATH/chroma/chroma.tar.gz" ]; then
        echo "${RED}✗ ChromaDB backup not found in $BACKUP_PATH/chroma/${NC}"
        exit 1
    fi
    
    # Get volume name
    VOLUME_NAME=$($DOCKER_COMPOSE -f docker-compose.prod.yml --env-file .env.prod ps -q backend | xargs docker inspect --format '{{ range .Mounts }}{{ if eq .Destination "/app/data/chroma" }}{{ .Name }}{{ end }}{{ end }}')
    
    if [ -z "$VOLUME_NAME" ]; then
        echo "${RED}✗ Could not find ChromaDB volume${NC}"
    else
        # Stop backend and celery to avoid conflicts
        echo "Stopping backend and celery services..."
        $DOCKER_COMPOSE -f docker-compose.prod.yml --env-file .env.prod stop backend celery_worker
        
        # Restore data
        docker run --rm -v "$VOLUME_NAME:/target" -v "$(pwd)/$BACKUP_PATH/chroma:/backup" alpine \
            sh -c "rm -rf /target/* && tar xzf /backup/chroma.tar.gz -C /target"
        
        if [ $? -eq 0 ]; then
            echo "${GREEN}✓ ChromaDB restore complete${NC}"
        else
            echo "${RED}✗ ChromaDB restore failed${NC}"
        fi
        
        # Restart services
        echo "Restarting services..."
        $DOCKER_COMPOSE -f docker-compose.prod.yml --env-file .env.prod start backend celery_worker
    fi
    echo ""
fi

echo "${GREEN}========================================${NC}"
echo "${GREEN}Restore Complete! 🎉${NC}"
echo "${GREEN}========================================${NC}"
echo ""
echo "Please verify your data:"
echo "  Check health: ./scripts/health-check.sh"
echo "  View logs: ./scripts/logs.sh"