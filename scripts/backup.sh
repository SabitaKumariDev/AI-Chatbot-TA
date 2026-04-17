#!/bin/bash

# ClassroomRAG Backup Script
# Creates backups of MongoDB and ChromaDB data

set -e

RED='\033[0;31m'
GREEN='\033[0;32m'
YELLOW='\033[1;33m'
NC='\033[0m'

BACKUP_DIR=${1:-"./backups"}
TIMESTAMP=$(date +%Y%m%d_%H%M%S)
BACKUP_PATH="$BACKUP_DIR/$TIMESTAMP"

echo "${GREEN}========================================${NC}"
echo "${GREEN}ClassroomRAG Backup${NC}"
echo "${GREEN}========================================${NC}"
echo ""

# Create backup directory
mkdir -p "$BACKUP_PATH"

echo "${YELLOW}Backup location: $BACKUP_PATH${NC}"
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

# Backup MongoDB
echo "${YELLOW}Step 1: Backing up MongoDB...${NC}"
MONGO_BACKUP_PATH="$BACKUP_PATH/mongodb"
mkdir -p "$MONGO_BACKUP_PATH"

$DOCKER_COMPOSE -f docker-compose.prod.yml --env-file .env.prod exec -T mongodb \
    mongodump --archive --gzip | cat > "$MONGO_BACKUP_PATH/dump.archive.gz"

if [ $? -eq 0 ]; then
    echo "${GREEN}✓ MongoDB backup complete${NC}"
    echo "  Size: $(du -h "$MONGO_BACKUP_PATH/dump.archive.gz" | cut -f1)"
else
    echo "${RED}✗ MongoDB backup failed${NC}"
    exit 1
fi
echo ""

# Backup ChromaDB
echo "${YELLOW}Step 2: Backing up ChromaDB vector store...${NC}"
CHROMA_BACKUP_PATH="$BACKUP_PATH/chroma"
mkdir -p "$CHROMA_BACKUP_PATH"

# Get volume name
VOLUME_NAME=$($DOCKER_COMPOSE -f docker-compose.prod.yml --env-file .env.prod ps -q backend | xargs docker inspect --format '{{ range .Mounts }}{{ if eq .Destination "/app/data/chroma" }}{{ .Name }}{{ end }}{{ end }}')

if [ -z "$VOLUME_NAME" ]; then
    echo "${RED}✗ Could not find ChromaDB volume${NC}"
else
    # Create a temporary container to copy data
    docker run --rm -v "$VOLUME_NAME:/source" -v "$(pwd)/$CHROMA_BACKUP_PATH:/backup" alpine \
        tar czf /backup/chroma.tar.gz -C /source .
    
    if [ $? -eq 0 ]; then
        echo "${GREEN}✓ ChromaDB backup complete${NC}"
        echo "  Size: $(du -h "$CHROMA_BACKUP_PATH/chroma.tar.gz" | cut -f1)"
    else
        echo "${RED}✗ ChromaDB backup failed${NC}"
    fi
fi
echo ""

# Create backup metadata
echo "${YELLOW}Step 3: Creating backup metadata...${NC}"
cat > "$BACKUP_PATH/metadata.txt" << EOF
Backup Timestamp: $TIMESTAMP
Backup Date: $(date)
ClassroomRAG Version: Production
MongoDB: Backed up
ChromaDB: Backed up

Restore Instructions:
  MongoDB: ./scripts/restore.sh $BACKUP_PATH mongodb
  ChromaDB: ./scripts/restore.sh $BACKUP_PATH chroma
  Full: ./scripts/restore.sh $BACKUP_PATH
EOF
echo "${GREEN}✓ Metadata created${NC}"
echo ""

# Calculate total backup size
TOTAL_SIZE=$(du -sh "$BACKUP_PATH" | cut -f1)

echo "${GREEN}========================================${NC}"
echo "${GREEN}Backup Complete! 🎉${NC}"
echo "${GREEN}========================================${NC}"
echo ""
echo "Location: $BACKUP_PATH"
echo "Total size: $TOTAL_SIZE"
echo ""
echo "To restore this backup:"
echo "  ./scripts/restore.sh $BACKUP_PATH"
echo ""

# Cleanup old backups (keep last 7)
echo "${YELLOW}Cleaning up old backups (keeping last 7)...${NC}"
ls -dt $BACKUP_DIR/*/ | tail -n +8 | xargs rm -rf 2>/dev/null || true
echo "${GREEN}✓ Cleanup complete${NC}"