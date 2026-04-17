# ClassroomRAG Production Deployment Guide

Complete guide for deploying ClassroomRAG in production environments using Docker Compose.

## Table of Contents

- [Architecture Overview](#architecture-overview)
- [Prerequisites](#prerequisites)
- [Quick Start](#quick-start)
- [Environment Configuration](#environment-configuration)
- [Deployment Options](#deployment-options)
- [Health Checks](#health-checks)
- [Persistence & Volumes](#persistence--volumes)
- [Operational Scripts](#operational-scripts)
- [Security](#security)
- [Monitoring & Metrics](#monitoring--metrics)
- [Backup & Restore](#backup--restore)
- [Troubleshooting](#troubleshooting)
- [Scaling](#scaling)
- [Known Limitations](#known-limitations)

---

## Architecture Overview

```
┌─────────────────────────────────────────────────────────┐
│                    Production Stack                      │
├─────────────────────────────────────────────────────────┤
│                                                           │
│  ┌──────────┐    ┌──────────┐    ┌──────────────────┐  │
│  │ Frontend │───▶│ Backend  │───▶│ Vector Store     │  │
│  │ (React)  │    │ (FastAPI)│    │ (ChromaDB)       │  │
│  │ :3000    │    │ :8001    │    │                  │  │
│  └──────────┘    └──────────┘    └──────────────────┘  │
│                        │                                 │
│                        ▼                                 │
│              ┌──────────────────┐                       │
│              │    MongoDB       │                       │
│              │    :27017        │                       │
│              └──────────────────┘                       │
│                        │                                 │
│                        ▼                                 │
│       ┌────────────────┴────────────────┐              │
│       │                                  │              │
│  ┌────▼────┐                    ┌───────▼──────┐      │
│  │  Redis  │◀──────────────────▶│Celery Worker │      │
│  │  :6379  │   (Broker/Backend) │              │      │
│  └─────────┘                    └──────────────┘      │
│       │                                                 │
│       ▼                                                 │
│  ┌──────────────┐                                      │
│  │ Prometheus   │  (Optional)                          │
│  │ :9090        │                                      │
│  └──────────────┘                                      │
└─────────────────────────────────────────────────────────┘
```

### Service Descriptions

| Service | Purpose | Port | Health Check |
|---------|---------|------|--------------|
| **Frontend** | React UI served via static hosting | 3000 | HTTP GET / |
| **Backend** | FastAPI REST API | 8001 | /api/health/ready |
| **MongoDB** | Primary database | 27017 | mongosh ping |
| **Redis** | Message broker & cache | 6379 | redis-cli ping |
| **Celery Worker** | Async document ingestion | N/A | celery inspect |
| **Prometheus** | Metrics collection (optional) | 9090 | HTTP GET /-/healthy |

---

## Prerequisites

### System Requirements

- **OS**: Linux (Ubuntu 22.04 LTS recommended), macOS, or Windows with WSL2
- **CPU**: 2+ cores (4+ recommended)
- **RAM**: 4GB minimum, 8GB+ recommended
- **Disk**: 10GB+ free space (depends on document corpus size)
- **Docker**: 20.10+ or Docker Desktop
- **Docker Compose**: 2.0+ (or `docker compose` plugin)

### Software Dependencies

```bash
# Check Docker
docker --version
# Required: Docker version 20.10+

# Check Docker Compose
docker compose version
# Required: Docker Compose version 2.0+
```

### Network Requirements

- Ports 3000, 8001, 27017, 6379 available (or configure alternative ports)
- Internet access for Docker image pulls
- (Production) Domain name and DNS configured for public access

---

## Quick Start

### Step 1: Clone Repository

```bash
git clone https://github.com/your-org/classroomrag.git
cd classroomrag
```

### Step 2: Configure Environment

```bash
# Copy example environment file
cp .env.prod.example .env.prod

# Edit with your production values
nano .env.prod
```

**Minimum required changes:**
- `MONGO_ROOT_PASSWORD`: Set strong password
- `JWT_SECRET_KEY`: Generate with `openssl rand -hex 32`
- `EMERGENT_LLM_KEY`: Add your Emergent universal key
- `PROFESSOR_CODE`, `PROFESSOR_PASSWORD`: Set admin credentials
- `CORS_ORIGINS`: Set your domain
- `REACT_APP_BACKEND_URL`: Set your backend URL

### Step 3: Deploy

```bash
./scripts/deploy.sh
```

This script will:
1. Stop any existing containers
2. Build Docker images
3. Start all services
4. Wait for health checks
5. Run database seed

### Step 4: Verify

```bash
./scripts/health-check.sh
```

Access your application:
- Frontend: http://localhost:3000
- Backend API: http://localhost:8001
- API Docs: http://localhost:8001/docs

---

## Environment Configuration

### Environment File Structure

Create `.env.prod` from `.env.prod.example`:

```bash
# MongoDB
MONGO_ROOT_USER=classroomrag_admin
MONGO_ROOT_PASSWORD=<strong-password>
DB_NAME=classroom_rag_db

# API Security
JWT_SECRET_KEY=<generated-secret>
CORS_ORIGINS=https://yourdomain.com

# Frontend
REACT_APP_BACKEND_URL=https://api.yourdomain.com

# LLM Provider
EMERGENT_LLM_KEY=sk-emergent-xxxxx
OPENAI_MODEL=gpt-5.2

# Admin Account
PROFESSOR_CODE=<secure-code>
PROFESSOR_EMAIL=admin@yourdomain.com
PROFESSOR_PASSWORD=<strong-password>

# Rate Limiting
RATE_LIMIT_ENABLED=true
RATE_LIMIT_ASK_REQUESTS=20
RATE_LIMIT_ASK_WINDOW=60

# Logging
LOG_LEVEL=INFO
```

### Critical Environment Variables

| Variable | Required | Description | Example |
|----------|----------|-------------|---------|
| `MONGO_ROOT_PASSWORD` | ✅ | MongoDB root password | `MyStr0ngP@ssw0rd!` |
| `JWT_SECRET_KEY` | ✅ | JWT signing secret | Generate with `openssl rand -hex 32` |
| `EMERGENT_LLM_KEY` | ✅ | Universal LLM key | `sk-emergent-xxxxx` |
| `PROFESSOR_PASSWORD` | ✅ | Admin password | `AdminP@ss123!` |
| `CORS_ORIGINS` | ✅ | Allowed origins | `https://yourdomain.com` |
| `REACT_APP_BACKEND_URL` | ✅ | Backend URL for frontend | `https://api.yourdomain.com` |

### Validation at Startup

The backend validates critical environment variables on startup. Missing required variables will cause startup failure with clear error messages in logs.

---

## Deployment Options

### Option 1: Docker Compose (Recommended)

**Use case**: Single server, small to medium scale, easy management

```bash
# Deploy
./scripts/deploy.sh

# Or manually
docker compose -f docker-compose.prod.yml --env-file .env.prod up -d

# With Prometheus monitoring
docker compose -f docker-compose.prod.yml --env-file .env.prod --profile monitoring up -d
```

**Pros:**
- Simple setup
- All services managed together
- Built-in networking
- Easy local development parity

**Cons:**
- Single point of failure
- Limited horizontal scaling
- All services share host resources

### Option 2: Kubernetes

**Use case**: Large scale, high availability, auto-scaling

See `/docs/kubernetes/` for Kubernetes manifests and Helm charts (to be created).

### Option 3: Cloud Platform (AWS/GCP/Azure)

**Use case**: Managed services, enterprise-grade

Example AWS deployment:
- **Frontend**: S3 + CloudFront
- **Backend**: ECS Fargate or EKS
- **MongoDB**: DocumentDB or MongoDB Atlas
- **Redis**: ElastiCache
- **Vector Store**: EFS shared volume

### Option 4: Managed Kubernetes (EKS/GKE/AKS)

Combine benefits of Kubernetes with managed control plane.

---

## Health Checks

### Health Check Endpoints

| Endpoint | Purpose | Success Status | Use Case |
|----------|---------|----------------|----------|
| `/api/health/live` | Liveness probe | 200 | Process alive? |
| `/api/health/ready` | Readiness probe | 200 | Ready for traffic? |
| `/api/health` | Basic health | 200 | Simple check |

### Liveness Check

**Endpoint**: `GET /api/health/live`

Minimal check - is the process running?

```bash
curl http://localhost:8001/api/health/live
```

**Response:**
```json
{
  "status": "alive",
  "timestamp": "2025-01-08T14:30:00Z"
}
```

### Readiness Check

**Endpoint**: `GET /api/health/ready`

Comprehensive check - are all dependencies ready?

```bash
curl http://localhost:8001/api/health/ready
```

**Response:**
```json
{
  "status": "ready",
  "timestamp": "2025-01-08T14:30:00Z",
  "checks": {
    "mongodb": {"status": "healthy", "message": "Connected"},
    "redis": {"status": "healthy", "message": "Connected"},
    "vector_store": {"status": "healthy", "stats": {...}},
    "celery": {"status": "healthy", "workers": ["celery@worker1"]}
  }
}
```

**Failure Response (503):**
```json
{
  "status": "unhealthy",
  "checks": {
    "mongodb": {"status": "unhealthy", "error": "Connection refused"}
  }
}
```

### Docker Health Checks

All services include built-in Docker health checks:

```yaml
# Backend
healthcheck:
  test: ["CMD", "curl", "-f", "http://localhost:8001/api/health"]
  interval: 30s
  timeout: 10s
  retries: 3
  start_period: 60s
```

View health status:
```bash
docker compose -f docker-compose.prod.yml ps
```

### Automated Health Monitoring

```bash
# Run health check script
./scripts/health-check.sh

# Schedule periodic checks (cron)
*/5 * * * * /app/scripts/health-check.sh >> /var/log/classroomrag-health.log 2>&1
```

---

## Persistence & Volumes

### Volume Configuration

All data persists in Docker volumes:

| Volume | Purpose | Backup Priority | Typical Size |
|--------|---------|-----------------|--------------|
| `mongo_data` | Database | 🔴 Critical | 1-10GB |
| `chroma_data` | Vector embeddings | 🔴 Critical | 500MB-5GB |
| `redis_data` | Cache & queues | 🟡 Optional | 10-100MB |
| `backend_logs` | Application logs | 🟢 Optional | 100MB-1GB |
| `upload_temp` | Temp uploads | ⚪ Ephemeral | Varies |

### Volume Management

```bash
# List volumes
docker volume ls | grep classroomrag

# Inspect volume
docker volume inspect <volume-name>

# Backup volume (see Backup section)
./scripts/backup.sh

# Remove all volumes (DANGEROUS - deletes all data)
docker compose -f docker-compose.prod.yml down -v
```

### Data Persistence Strategy

#### MongoDB
- **Storage**: `/data/db` mapped to `mongo_data` volume
- **Backup**: Daily automated backups recommended
- **Recovery**: Restore from mongodump archive

#### ChromaDB
- **Storage**: `/app/data/chroma` mapped to `chroma_data` volume
- **Backup**: Tarball of entire directory
- **Recovery**: Extract tarball to volume

#### Redis
- **Storage**: `/data` with AOF persistence enabled
- **Backup**: Optional (cache can be rebuilt)
- **Recovery**: Let Redis rebuild from AOF

### Uploaded Files

Temporary uploads stored in `/tmp/classrag_uploads` (mapped to `upload_temp` volume). Files are processed then deleted. For permanent file storage, consider:
- S3-compatible object storage
- Shared NFS volume
- Persistent volume claims (Kubernetes)

---

## Operational Scripts

### Available Scripts

All scripts located in `/app/scripts/`:

#### 1. Deploy Script

```bash
./scripts/deploy.sh
```

**Purpose**: First-time deployment or full redeployment
**Actions**:
- Stops existing containers
- Builds images from scratch
- Starts all services
- Waits for health checks
- Seeds database

#### 2. Restart Script

```bash
# Restart all services
./scripts/restart.sh

# Restart specific service
./scripts/restart.sh backend
./scripts/restart.sh celery_worker
```

**Use cases**:
- Apply configuration changes
- Recover from service hang
- Update environment variables (requires rebuild for some)

#### 3. Logs Script

```bash
# View all logs (follows)
./scripts/logs.sh

# View specific service
./scripts/logs.sh backend

# View last N lines
./scripts/logs.sh backend 500
```

**Use cases**:
- Debugging issues
- Monitoring real-time activity
- Audit trail

#### 4. Health Check Script

```bash
./scripts/health-check.sh
```

**Purpose**: Comprehensive health report for all services
**Output**: Container status, health endpoints, database connectivity

#### 5. Backup Script

```bash
# Backup to default location (./backups)
./scripts/backup.sh

# Backup to custom location
./scripts/backup.sh /mnt/backups
```

**Purpose**: Create complete backup of MongoDB and ChromaDB
**Retention**: Keeps last 7 backups automatically

#### 6. Restore Script

```bash
# Restore complete backup
./scripts/restore.sh ./backups/20250108_143022

# Restore only MongoDB
./scripts/restore.sh ./backups/20250108_143022 mongodb

# Restore only ChromaDB
./scripts/restore.sh ./backups/20250108_143022 chroma
```

**Purpose**: Restore from backup (destructive operation)
**Warning**: Requires confirmation prompt

### Script Permissions

Scripts should be executable:
```bash
chmod +x scripts/*.sh
```

---

## Security

### Security Checklist

- [ ] Changed all default passwords in `.env.prod`
- [ ] Generated strong JWT secret (32+ characters)
- [ ] Configured CORS with specific allowed origins (not `*`)
- [ ] Enabled MongoDB authentication
- [ ] Set appropriate rate limits
- [ ] Configured firewall rules
- [ ] Enabled HTTPS/TLS (reverse proxy)
- [ ] Reviewed log levels (avoid DEBUG in production)
- [ ] Secured `.env.prod` file (chmod 600)
- [ ] Disabled unnecessary exposed ports
- [ ] Configured backup encryption
- [ ] Set up monitoring alerts

### CORS Configuration

**Development:**
```bash
CORS_ORIGINS=*
```

**Production:**
```bash
# Single origin
CORS_ORIGINS=https://yourdomain.com

# Multiple origins (comma-separated)
CORS_ORIGINS=https://yourdomain.com,https://app.yourdomain.com
```

### JWT Secret Generation

```bash
# Generate secure secret
openssl rand -hex 32

# Or using Python
python3 -c "import secrets; print(secrets.token_hex(32))"
```

### MongoDB Authentication

Production deployment automatically enables authentication:

```yaml
environment:
  MONGO_INITDB_ROOT_USERNAME: ${MONGO_ROOT_USER}
  MONGO_INITDB_ROOT_PASSWORD: ${MONGO_ROOT_PASSWORD}
```

Connection string includes credentials:
```
mongodb://user:password@mongodb:27017/database?authSource=admin
```

### Rate Limiting

Built-in rate limiting protects against abuse:

```bash
# Auth endpoints: 10 requests per 60 seconds
RATE_LIMIT_AUTH_REQUESTS=10
RATE_LIMIT_AUTH_WINDOW=60

# Query endpoints: 20 requests per 60 seconds
RATE_LIMIT_ASK_REQUESTS=20
RATE_LIMIT_ASK_WINDOW=60

# Ingestion: 10 requests per hour
RATE_LIMIT_INGEST_REQUESTS=10
RATE_LIMIT_INGEST_WINDOW=3600
```

Adjust based on your traffic patterns.

### Network Security

#### Internal Docker Network

All services communicate via private Docker network (`classroomrag_network`). No external access except exposed ports.

#### Firewall Rules (UFW Example)

```bash
# Allow SSH
sudo ufw allow 22/tcp

# Allow HTTP/HTTPS (if reverse proxy)
sudo ufw allow 80/tcp
sudo ufw allow 443/tcp

# Block direct access to services (optional)
# sudo ufw deny 3000/tcp
# sudo ufw deny 8001/tcp
# sudo ufw deny 27017/tcp
# sudo ufw deny 6379/tcp

# Enable firewall
sudo ufw enable
```

#### Reverse Proxy (Recommended)

Use Nginx, Traefik, or Caddy to:
- Terminate TLS/SSL
- Route traffic to services
- Add additional security headers
- Rate limit at network level

**Example Nginx Configuration:**

```nginx
# /etc/nginx/sites-available/classroomrag
server {
    listen 80;
    server_name yourdomain.com;
    return 301 https://$server_name$request_uri;
}

server {
    listen 443 ssl http2;
    server_name yourdomain.com;
    
    ssl_certificate /etc/letsencrypt/live/yourdomain.com/fullchain.pem;
    ssl_certificate_key /etc/letsencrypt/live/yourdomain.com/privkey.pem;
    
    # Frontend
    location / {
        proxy_pass http://localhost:3000;
        proxy_set_header Host $host;
        proxy_set_header X-Real-IP $remote_addr;
    }
    
    # Backend API
    location /api {
        proxy_pass http://localhost:8001;
        proxy_set_header Host $host;
        proxy_set_header X-Real-IP $remote_addr;
        
        # SSE support for streaming
        proxy_buffering off;
        proxy_cache off;
        proxy_read_timeout 300s;
    }
}
```

### File Permissions

```bash
# Protect environment file
chmod 600 .env.prod

# Protect backup directory
chmod 700 backups/

# Script permissions
chmod 755 scripts/*.sh
```

---

## Monitoring & Metrics

### Prometheus Integration

Start with monitoring profile:

```bash
docker compose -f docker-compose.prod.yml --env-file .env.prod --profile monitoring up -d
```

Access Prometheus: http://localhost:9090

### Available Metrics

ClassroomRAG exposes metrics at `/api/metrics`:

```bash
curl http://localhost:8001/api/metrics
```

#### Custom Application Metrics

| Metric | Type | Description |
|--------|------|-------------|
| `rag_queries_total` | Counter | Total RAG queries by status |
| `rag_retrieval_duration_seconds` | Histogram | Retrieval latency |
| `rag_generation_duration_seconds` | Histogram | Generation latency |
| `rag_total_duration_seconds` | Histogram | End-to-end latency |
| `rag_chunks_retrieved` | Histogram | Number of chunks retrieved |
| `rag_fallback_total` | Counter | Fallback responses triggered |

#### MongoDB Metrics

Scraped at `/api/metrics`:
- Ingestion job counts by status
- Document counts per course
- Average job duration
- Query log statistics

#### System Metrics

For system-level metrics (CPU, memory, disk), add exporters:

```yaml
# docker-compose.prod.yml additions
node_exporter:
  image: prom/node-exporter:latest
  ports:
    - "9100:9100"
  volumes:
    - /proc:/host/proc:ro
    - /sys:/host/sys:ro
    - /:/rootfs:ro
```

### Prometheus Queries

**Example queries:**

```promql
# Average query latency (last 5 minutes)
rate(rag_total_duration_seconds_sum[5m]) / rate(rag_total_duration_seconds_count[5m])

# Queries per second
rate(rag_queries_total[1m])

# Error rate
rate(rag_queries_total{status="error"}[5m]) / rate(rag_queries_total[5m])

# 95th percentile retrieval latency
histogram_quantile(0.95, rate(rag_retrieval_duration_seconds_bucket[5m]))
```

### Grafana Dashboard (Optional)

Add Grafana for visualization:

```yaml
# docker-compose.prod.yml additions
grafana:
  image: grafana/grafana:latest
  ports:
    - "3001:3000"
  environment:
    - GF_SECURITY_ADMIN_PASSWORD=admin
  volumes:
    - grafana_data:/var/lib/grafana
```

Import ClassroomRAG dashboard from `/docs/grafana/dashboard.json` (to be created).

### Application Logging

**Structured JSON logging** is enabled by default:

```json
{
  "timestamp": "2025-01-08T14:30:00Z",
  "level": "INFO",
  "logger": "server",
  "request_id": "abc123",
  "message": "RAG query completed",
  "duration_ms": 1234,
  "user_id": "user123"
}
```

**View logs:**
```bash
./scripts/logs.sh backend | jq .
```

**Log levels:**
- `DEBUG`: Verbose debugging (avoid in production)
- `INFO`: Normal operations (default)
- `WARNING`: Potential issues
- `ERROR`: Errors that need attention
- `CRITICAL`: Service-impacting failures

---

## Backup & Restore

### Backup Strategy

#### Automated Backups (Recommended)

```bash
# Add to crontab
crontab -e

# Daily backup at 2 AM
0 2 * * * /app/scripts/backup.sh /mnt/backups >> /var/log/classroomrag-backup.log 2>&1
```

#### Manual Backup

```bash
./scripts/backup.sh
```

**Output:**
```
Backups saved to: ./backups/20250108_143022/
├── mongodb/
│   └── dump.archive.gz
├── chroma/
│   └── chroma.tar.gz
└── metadata.txt
```

### Restore from Backup

```bash
# List available backups
ls -lh backups/

# Restore complete backup
./scripts/restore.sh backups/20250108_143022

# Restore only MongoDB
./scripts/restore.sh backups/20250108_143022 mongodb
```

**Warning**: Restore is destructive and will overwrite current data.

### Backup to Remote Storage

#### S3 Example

```bash
# After local backup, sync to S3
aws s3 sync ./backups/ s3://my-bucket/classroomrag-backups/ --delete
```

#### Rsync to Remote Server

```bash
# Sync to remote backup server
rsync -avz --delete ./backups/ user@backup-server:/backups/classroomrag/
```

### Backup Testing

Regularly test backups:

```bash
# 1. Create test backup
./scripts/backup.sh ./test-backups

# 2. Deploy clean environment
docker compose -f docker-compose.prod.yml down -v
./scripts/deploy.sh

# 3. Restore from backup
./scripts/restore.sh ./test-backups

# 4. Verify data
curl http://localhost:8001/api/health/ready
```

### Retention Policy

Default retention: 7 days (automatic cleanup in backup script)

Adjust retention:
```bash
# Edit scripts/backup.sh
# Change: tail -n +8 to tail -n +15 (keep 14 backups)
```

---

## Troubleshooting

### Common Issues

#### 1. Backend Not Starting

**Symptoms:**
- Container exits immediately
- `docker ps` doesn't show backend

**Debug:**
```bash
./scripts/logs.sh backend

# Common causes:
# - Missing environment variables
# - MongoDB connection failure
# - Port conflict
```

**Solutions:**
```bash
# Check env file
cat .env.prod | grep -v PASSWORD

# Test MongoDB connectivity
docker compose -f docker-compose.prod.yml exec mongodb mongosh --eval "db.adminCommand('ping')"

# Check port availability
sudo lsof -i :8001
```

#### 2. Frontend Not Loading

**Symptoms:**
- Blank page
- Console errors about backend

**Debug:**
```bash
./scripts/logs.sh frontend

# Check if frontend can reach backend
docker compose exec frontend wget -O- http://backend:8001/api/health
```

**Solutions:**
```bash
# Verify REACT_APP_BACKEND_URL in .env.prod
grep REACT_APP_BACKEND_URL .env.prod

# Rebuild frontend with correct URL
docker compose -f docker-compose.prod.yml build frontend
docker compose -f docker-compose.prod.yml up -d frontend
```

#### 3. Celery Worker Not Processing Jobs

**Symptoms:**
- Ingestion jobs stuck in "pending" or "processing"
- No celery worker in health check

**Debug:**
```bash
./scripts/logs.sh celery_worker

# Check Redis connectivity
docker compose exec celery_worker python -c "import redis; r=redis.from_url('redis://redis:6379/0'); print(r.ping())"

# Inspect Celery
docker compose exec celery_worker celery -A celery_app inspect active
```

**Solutions:**
```bash
# Restart worker
./scripts/restart.sh celery_worker

# Check for hung tasks
docker compose exec celery_worker celery -A celery_app inspect active
docker compose exec celery_worker celery -A celery_app purge
```

#### 4. MongoDB Connection Refused

**Symptoms:**
- Backend logs show "Connection refused" or "Auth failed"

**Debug:**
```bash
# Check MongoDB logs
./scripts/logs.sh mongodb

# Test connection
docker compose exec mongodb mongosh -u $MONGO_ROOT_USER -p $MONGO_ROOT_PASSWORD --authenticationDatabase admin
```

**Solutions:**
```bash
# Verify credentials in .env.prod
grep MONGO .env.prod

# Recreate MongoDB with fresh data
docker compose -f docker-compose.prod.yml down
docker volume rm <project>_mongo_data
./scripts/deploy.sh
```

#### 5. Out of Disk Space

**Symptoms:**
- Services crashing
- Write errors in logs

**Debug:**
```bash
# Check disk usage
df -h

# Check Docker disk usage
docker system df
```

**Solutions:**
```bash
# Clean up Docker
docker system prune -a --volumes

# Check volume sizes
docker system df -v

# Move volumes to larger disk
# (requires backup, recreate, restore)
```

#### 6. High Memory Usage

**Symptoms:**
- System slowdown
- OOM kills in logs

**Debug:**
```bash
# Check container memory
docker stats --no-stream

# Check system memory
free -h
```

**Solutions:**
```bash
# Add memory limits to docker-compose.prod.yml
services:
  backend:
    mem_limit: 2g
    mem_reservation: 1g

# Or configure swap
sudo fallocate -l 4G /swapfile
sudo chmod 600 /swapfile
sudo mkswap /swapfile
sudo swapon /swapfile
```

### Debugging Tools

```bash
# Enter container shell
docker compose exec backend bash
docker compose exec mongodb mongosh

# Check network connectivity
docker compose exec backend curl http://mongodb:27017
docker compose exec backend redis-cli -h redis ping

# View environment variables
docker compose exec backend env | grep MONGO

# Check running processes
docker compose exec backend ps aux
```

### Log Analysis

```bash
# Search logs for errors
./scripts/logs.sh backend | grep -i error

# Filter JSON logs
./scripts/logs.sh backend | jq 'select(.level == "ERROR")'

# Count errors by type
./scripts/logs.sh backend | jq -r .message | sort | uniq -c | sort -rn
```

### Health Check Debug

```bash
# Detailed readiness check
curl -s http://localhost:8001/api/health/ready | jq .

# Check specific service
curl -s http://localhost:8001/api/health/ready | jq .checks.mongodb
```

---

## Scaling

### Vertical Scaling

**Increase resources for existing containers:**

```yaml
# docker-compose.prod.yml
services:
  backend:
    deploy:
      resources:
        limits:
          cpus: '2.0'
          memory: 4G
        reservations:
          cpus: '1.0'
          memory: 2G
```

### Horizontal Scaling

#### Scale Backend

```bash
# Run multiple backend instances behind load balancer
docker compose -f docker-compose.prod.yml up -d --scale backend=3
```

**Requirements:**
- Load balancer (Nginx, HAProxy, Traefik)
- Stateless backend (already implemented)
- Shared MongoDB and Redis

#### Scale Celery Workers

```bash
# Add more workers for ingestion throughput
docker compose -f docker-compose.prod.yml up -d --scale celery_worker=4
```

### Load Balancing

**Nginx example:**

```nginx
upstream backend_servers {
    least_conn;
    server localhost:8001;
    server localhost:8002;
    server localhost:8003;
}

server {
    location /api {
        proxy_pass http://backend_servers;
    }
}
```

### Database Scaling

#### MongoDB Scaling

**Replica Set** (High Availability):
```yaml
# Replace single mongo with replica set
mongodb-primary:
  image: mongo:7.0
  command: mongod --replSet rs0

mongodb-secondary-1:
  image: mongo:7.0
  command: mongod --replSet rs0

mongodb-secondary-2:
  image: mongo:7.0
  command: mongod --replSet rs0
```

**Sharding** (Horizontal Scale):
- For very large datasets (100GB+)
- Requires MongoDB sharding configuration
- Beyond scope of this guide

#### Redis Scaling

**Redis Cluster** or **Redis Sentinel** for:
- High availability
- Automatic failover
- Read replicas

### Vector Store Scaling

**Current**: ChromaDB in single container

**Scaling options:**
1. **Shared volume**: Multiple backends access same ChromaDB via NFS/EFS
2. **Qdrant cluster**: Replace ChromaDB with Qdrant (supports distributed mode)
3. **Managed vector DB**: Pinecone, Weaviate Cloud, Zilliz

### Scaling Limits

Current architecture limits:
- **Backend**: Can scale horizontally (stateless)
- **Celery**: Can scale horizontally (shared queue)
- **MongoDB**: Single instance (can upgrade to replica set)
- **Redis**: Single instance (can upgrade to cluster)
- **ChromaDB**: Single instance (volume shared or migrate to Qdrant)

For >100 concurrent users or >1TB data, consider:
- Kubernetes deployment
- Managed database services
- Distributed vector store
- CDN for frontend

---

## Known Limitations

### Current Limitations

1. **Single-region deployment**
   - No multi-region support
   - No geo-replication
   - Mitigation: Deploy in primary user region

2. **ChromaDB single instance**
   - Cannot distribute vector store
   - Storage limited by single volume
   - Mitigation: Use NFS/EFS or migrate to Qdrant

3. **No built-in CDN**
   - Frontend served from single location
   - Mitigation: Add CloudFront/Cloudflare

4. **No automatic SSL/TLS**
   - Requires reverse proxy setup
   - Mitigation: Use Caddy (auto HTTPS) or Certbot

5. **Limited observability**
   - Basic metrics only
   - No distributed tracing
   - Mitigation: Add Jaeger/Tempo for tracing

6. **No built-in secrets management**
   - Secrets in .env file
   - Mitigation: Use Docker secrets or Vault

7. **File upload size limits**
   - Limited by reverse proxy (typically 100MB)
   - Mitigation: Configure nginx `client_max_body_size`

8. **No multi-tenancy isolation**
   - All workspaces share same infrastructure
   - Risk of noisy neighbor
   - Mitigation: Resource limits per container

### Production Readiness Checklist

- [x] Containerized deployment
- [x] Health checks
- [x] Persistent storage
- [x] Backup & restore
- [x] Structured logging
- [x] Metrics collection
- [x] Rate limiting
- [x] Authentication & authorization
- [x] CORS configuration
- [ ] SSL/TLS (requires reverse proxy)
- [ ] Distributed tracing
- [ ] Secrets management
- [ ] Auto-scaling
- [ ] Multi-region deployment
- [ ] Disaster recovery plan

### Recommended Next Steps

After deploying this production configuration:

1. **Add SSL/TLS** via reverse proxy (Nginx + Let's Encrypt)
2. **Set up monitoring alerts** (Prometheus AlertManager + PagerDuty/Slack)
3. **Implement secrets management** (Docker secrets or HashiCorp Vault)
4. **Add distributed tracing** (Jaeger or Tempo)
5. **Configure CDN** (CloudFront, Cloudflare)
6. **Set up CI/CD** (GitHub Actions, GitLab CI)
7. **Create runbook** for common incidents
8. **Conduct disaster recovery drill**
9. **Performance testing** (load testing with Locust or k6)
10. **Security audit** (pen testing, dependency scanning)

---

## Additional Resources

### Documentation

- [API Guide](/app/API_GUIDE.md)
- [Evaluation Harness](/app/memory/EVALUATION.md)
- [Observability](/app/memory/OBSERVABILITY.md)
- [Product Requirements](/app/memory/PRD.md)
- [Architecture Decisions](/app/docs/adr/)

### External Resources

- [Docker Compose Documentation](https://docs.docker.com/compose/)
- [FastAPI Deployment](https://fastapi.tiangolo.com/deployment/)
- [MongoDB Production Notes](https://docs.mongodb.com/manual/administration/production-notes/)
- [Redis Persistence](https://redis.io/topics/persistence)
- [Prometheus Best Practices](https://prometheus.io/docs/practices/)

### Support

- GitHub Issues: [Repository Issues](https://github.com/your-org/classroomrag/issues)
- Documentation: [Full Docs](/app/docs/)
- Community: [Discord/Slack]

---

## Appendix

### A. Environment Variable Reference

Complete list: see `.env.prod.example`

### B. Port Reference

| Port | Service | Purpose |
|------|---------|---------|
| 3000 | Frontend | React UI |
| 8001 | Backend | FastAPI REST API |
| 27017 | MongoDB | Database |
| 6379 | Redis | Cache & broker |
| 9090 | Prometheus | Metrics (optional) |

### C. Volume Reference

| Volume | Mount Point | Purpose |
|--------|-------------|---------|
| `mongo_data` | `/data/db` | MongoDB storage |
| `chroma_data` | `/app/data/chroma` | Vector embeddings |
| `redis_data` | `/data` | Redis persistence |
| `backend_logs` | `/app/logs` | Application logs |
| `upload_temp` | `/tmp/classrag_uploads` | Temp file uploads |

### D. Docker Compose Commands Quick Reference

```bash
# Start services
docker compose -f docker-compose.prod.yml --env-file .env.prod up -d

# Stop services
docker compose -f docker-compose.prod.yml down

# View logs
docker compose -f docker-compose.prod.yml logs -f [service]

# Restart service
docker compose -f docker-compose.prod.yml restart [service]

# Rebuild service
docker compose -f docker-compose.prod.yml build [service]

# Scale service
docker compose -f docker-compose.prod.yml up -d --scale backend=3

# Execute command in container
docker compose -f docker-compose.prod.yml exec [service] [command]

# View running containers
docker compose -f docker-compose.prod.yml ps

# Remove all containers and volumes (DANGEROUS)
docker compose -f docker-compose.prod.yml down -v
```

---

**Document Version**: 1.0  
**Last Updated**: 2025-01-08  
**Maintained By**: ClassroomRAG Team
