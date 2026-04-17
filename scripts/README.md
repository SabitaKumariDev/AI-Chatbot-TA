# ClassroomRAG Operational Scripts

Quick reference for operational scripts. For complete deployment guide, see [DEPLOYMENT_PRODUCTION.md](/app/DEPLOYMENT_PRODUCTION.md).

## Available Scripts

### 🚀 deploy.sh
**Purpose**: First-time deployment or complete redeployment

```bash
./scripts/deploy.sh
```

**What it does:**
1. Stops existing containers
2. Builds Docker images (no cache)
3. Starts all services
4. Waits for health checks (30 retries)
5. Seeds database with admin user

**Requirements:**
- `.env.prod` file must exist
- Docker and Docker Compose installed

---

### 🔄 restart.sh
**Purpose**: Restart services without rebuilding

```bash
# Restart all services
./scripts/restart.sh

# Restart specific service
./scripts/restart.sh backend
./scripts/restart.sh celery_worker
./scripts/restart.sh frontend
```

**Use cases:**
- Apply configuration changes
- Recover from service hang
- Clear memory leaks

---

### 📋 logs.sh
**Purpose**: View service logs

```bash
# View all logs (follows)
./scripts/logs.sh

# View specific service
./scripts/logs.sh backend

# View last N lines
./scripts/logs.sh backend 500
```

**Available services:**
- `backend` - FastAPI application
- `frontend` - React application
- `mongodb` - MongoDB database
- `redis` - Redis cache
- `celery_worker` - Async worker
- `prometheus` - Metrics collector

**Tip:** Pipe to `jq` for JSON log parsing:
```bash
./scripts/logs.sh backend | jq 'select(.level == "ERROR")'
```

---

### ✅ health-check.sh
**Purpose**: Comprehensive health check for all services

```bash
./scripts/health-check.sh
```

**Checks:**
- Docker container status
- Backend health endpoints (/api/health/live, /api/health/ready)
- Frontend accessibility
- MongoDB connectivity
- Redis connectivity
- Celery worker status
- Metrics endpoint

**Exit codes:**
- `0` - All services healthy
- `1` - One or more services unhealthy

**Use in monitoring:**
```bash
# Cron job (every 5 minutes)
*/5 * * * * /app/scripts/health-check.sh >> /var/log/classroomrag-health.log 2>&1
```

---

### 💾 backup.sh
**Purpose**: Backup MongoDB and ChromaDB data

```bash
# Default backup location (./backups)
./scripts/backup.sh

# Custom backup location
./scripts/backup.sh /mnt/backups
```

**Backup contents:**
- MongoDB full dump (compressed)
- ChromaDB vector store (tarball)
- Metadata file with timestamp

**Automatic cleanup:** Keeps last 7 backups

**Backup structure:**
```
backups/
└── 20250108_143022/
    ├── mongodb/
    │   └── dump.archive.gz
    ├── chroma/
    │   └── chroma.tar.gz
    └── metadata.txt
```

**Schedule automated backups:**
```bash
# Daily at 2 AM
0 2 * * * /app/scripts/backup.sh /mnt/backups >> /var/log/classroomrag-backup.log 2>&1
```

---

### 🔧 restore.sh
**Purpose**: Restore from backup

```bash
# Restore complete backup
./scripts/restore.sh ./backups/20250108_143022

# Restore only MongoDB
./scripts/restore.sh ./backups/20250108_143022 mongodb

# Restore only ChromaDB
./scripts/restore.sh ./backups/20250108_143022 chroma
```

**⚠️ WARNING:** This is a destructive operation!
- Requires confirmation prompt
- Overwrites existing data
- Stops affected services during restore

**Restore process:**
1. Prompts for confirmation
2. Stops relevant services
3. Restores data
4. Restarts services

---

## Quick Start

### Initial Deployment

```bash
# 1. Configure environment
cp .env.prod.example .env.prod
nano .env.prod

# 2. Deploy
./scripts/deploy.sh

# 3. Verify
./scripts/health-check.sh
```

### Daily Operations

```bash
# View logs
./scripts/logs.sh backend

# Check health
./scripts/health-check.sh

# Restart a service
./scripts/restart.sh celery_worker
```

### Backup & Restore

```bash
# Create backup
./scripts/backup.sh

# List backups
ls -lh backups/

# Restore if needed
./scripts/restore.sh backups/20250108_143022
```

---

## Common Workflows

### After Configuration Change

```bash
# 1. Update .env.prod
nano .env.prod

# 2. Restart affected service
./scripts/restart.sh backend

# 3. Verify
./scripts/health-check.sh
```

### Troubleshooting Service Issue

```bash
# 1. Check health
./scripts/health-check.sh

# 2. View logs
./scripts/logs.sh backend

# 3. Restart if needed
./scripts/restart.sh backend
```

### Before Maintenance

```bash
# 1. Create backup
./scripts/backup.sh

# 2. Verify backup
ls -lh backups/

# 3. Proceed with maintenance
# ...

# 4. Verify services after
./scripts/health-check.sh
```

### Disaster Recovery

```bash
# 1. Deploy clean environment
./scripts/deploy.sh

# 2. Restore from backup
./scripts/restore.sh backups/latest

# 3. Verify
./scripts/health-check.sh
./scripts/logs.sh backend
```

---

## Script Requirements

All scripts require:
- ✅ `.env.prod` file in `/app/` directory
- ✅ Docker and Docker Compose installed
- ✅ Execute permissions (`chmod +x scripts/*.sh`)

## Script Permissions

If scripts are not executable:

```bash
chmod +x scripts/*.sh
```

---

## Environment File

Scripts use `.env.prod` from the project root (`/app/.env.prod`).

**Create from example:**
```bash
cp .env.prod.example .env.prod
```

**Critical variables:**
- `MONGO_ROOT_PASSWORD`
- `JWT_SECRET_KEY`
- `EMERGENT_LLM_KEY`
- `PROFESSOR_PASSWORD`

See [DEPLOYMENT_PRODUCTION.md](/app/DEPLOYMENT_PRODUCTION.md) for complete environment configuration.

---

## Service Names

| Name | Description |
|------|-------------|
| `backend` | FastAPI REST API |
| `frontend` | React web application |
| `mongodb` | MongoDB database |
| `redis` | Redis cache & broker |
| `celery_worker` | Celery async worker |
| `prometheus` | Prometheus metrics (optional) |

---

## Exit Codes

| Code | Meaning |
|------|---------|
| `0` | Success |
| `1` | Error (check output) |

---

## Logging

All scripts output:
- ✅ Green checkmarks for success
- ❌ Red X marks for failure
- ℹ️ Yellow warnings for info

**Capture script output:**
```bash
./scripts/deploy.sh 2>&1 | tee deployment.log
```

---

## Support

- 📚 **Full Documentation**: [DEPLOYMENT_PRODUCTION.md](/app/DEPLOYMENT_PRODUCTION.md)
- 🐛 **Issues**: Check logs with `./scripts/logs.sh`
- 💬 **Help**: See [Troubleshooting](/app/DEPLOYMENT_PRODUCTION.md#troubleshooting) section

---

**Last Updated**: 2025-01-08
