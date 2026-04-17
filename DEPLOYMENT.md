# ClassroomRAG Deployment Guide

> **🚀 Production Deployment**  
> For complete production deployment with Docker Compose, health checks, backup/restore, and monitoring, see [DEPLOYMENT_PRODUCTION.md](DEPLOYMENT_PRODUCTION.md)

---

## Local Development Setup

### Prerequisites
- Python 3.9+
- Node.js 16+ & Yarn
- MongoDB 5.0+
- Redis 6.0+
- 4GB+ RAM
- 5GB+ disk space

### Step-by-Step Setup

1. **Clone or navigate to project**
   ```bash
   cd /app
   ```

2. **Install Backend Dependencies**
   ```bash
   cd backend
   pip install -r requirements.txt
   ```

3. **Install Frontend Dependencies**
   ```bash
   cd frontend
   yarn install
   ```

4. **Configure Environment**
   ```bash
   # Review backend/.env
   cat backend/.env
   
   # Key variables to customize:
   # - JWT_SECRET_KEY: Generate with `openssl rand -hex 32`
   # - PROFESSOR_CODE: Custom code for professor registration
   # - EMERGENT_LLM_KEY: Your Emergent API key
   ```

5. **Initialize Services**
   ```bash
   # Ensure MongoDB is running
   mongod --dbpath ./data/mongodb
   
   # Ensure Redis is running
   redis-server
   ```

6. **Seed Database**
   ```bash
   cd backend
   python seed.py  # Creates default professor account
   ```

7. **Start Backend Services**
   ```bash
   # Terminal 1: FastAPI Backend
   cd backend
   uvicorn server:app --host 0.0.0.0 --port 8001 --reload
   
   # Terminal 2: Celery Worker (async document processing)
   cd backend
   celery -A celery_app worker --loglevel=info
   ```

8. **Start Frontend**
   ```bash
   # Terminal 3: React Frontend
   cd frontend
   yarn start
   ```

9. **Access Application**
   - React UI: http://localhost:3000
   - API Docs: http://localhost:8001/docs
   - Health Check: http://localhost:8001/api/health/ready
   - Metrics: http://localhost:8001/api/metrics

## Production Deployment

### Option 1: Docker Compose (Recommended)

**See [DEPLOYMENT_PRODUCTION.md](DEPLOYMENT_PRODUCTION.md) for complete guide.**

Quick start:
```bash
# Build and start all services
docker-compose -f docker-compose.prod.yml up -d

# View logs
docker-compose -f docker-compose.prod.yml logs -f backend celery

# Health check
curl http://localhost:8001/api/health/ready

# Check service status
docker-compose -f docker-compose.prod.yml ps
```

**Services included:**
- `backend`: FastAPI server
- `celery`: Background worker for document processing
- `frontend`: React production build (served by Nginx)
- `mongodb`: Database
- `redis`: Cache and Celery broker
- `prometheus` (optional): Metrics collection

### Option 2: Supervisor (Single Server)

Emergent platform template uses supervisor:

```bash
# Check service status
sudo supervisorctl status

# Restart services
sudo supervisorctl restart backend
sudo supervisorctl restart celery
sudo supervisorctl restart frontend

# View logs
tail -f /var/log/supervisor/backend.err.log
tail -f /var/log/supervisor/celery.out.log
tail -f /var/log/supervisor/frontend.err.log
```

### Option 3: systemd Services (VPS/Cloud)

1. **Create service files**

   `/etc/systemd/system/classroomrag-backend.service`:
   ```ini
   [Unit]
   Description=ClassroomRAG FastAPI Backend
   After=network.target mongodb.service redis.service
   
   [Service]
   Type=simple
   User=www-data
   WorkingDirectory=/app/backend
   Environment="PATH=/usr/local/bin"
   ExecStart=/usr/local/bin/uvicorn server:app --host 0.0.0.0 --port 8001
   Restart=always
   RestartSec=10
   
   [Install]
   WantedBy=multi-user.target
   ```

   `/etc/systemd/system/classroomrag-celery.service`:
   ```ini
   [Unit]
   Description=ClassroomRAG Celery Worker
   After=network.target redis.service
   
   [Service]
   Type=simple
   User=www-data
   WorkingDirectory=/app/backend
   Environment="PATH=/usr/local/bin"
   ExecStart=/usr/local/bin/celery -A celery_app worker --loglevel=info
   Restart=always
   RestartSec=10
   
   [Install]
   WantedBy=multi-user.target
   ```

2. **Enable and start services**
   ```bash
   sudo systemctl daemon-reload
   sudo systemctl enable classroomrag-backend classroomrag-celery
   sudo systemctl start classroomrag-backend classroomrag-celery
   sudo systemctl status classroomrag-backend classroomrag-celery
   ```

### Option 4: Kubernetes Deployment

See `docs/k8s/` directory for Kubernetes manifests (if available).

Key resources:
- Deployment: Backend, Celery worker, Frontend
- Services: Internal ClusterIP services
- Ingress: External HTTP/HTTPS routing
- ConfigMap: Environment variables
- Secret: Sensitive credentials (JWT secret, API keys)
- PersistentVolumeClaim: ChromaDB and MongoDB data

## Security Hardening

### 1. Environment Variables

```bash
# Generate strong JWT secret
openssl rand -hex 32

# Update backend/.env
JWT_SECRET_KEY="<generated-64-char-hex>"
PROFESSOR_CODE="<your-custom-professor-code>"

# Lock down CORS in production
CORS_ORIGINS="https://yourdomain.com,https://www.yourdomain.com"
```

### 2. MongoDB Authentication

```bash
# Connect to MongoDB
mongo

# Create admin user
> use admin
> db.createUser({
    user: "admin",
    pwd: "<strong-admin-password>",
    roles: ["userAdminAnyDatabase", "dbAdminAnyDatabase"]
  })

# Create application user
> use classroom_rag_db
> db.createUser({
    user: "classrag_app",
    pwd: "<strong-app-password>",
    roles: ["readWrite"]
  })

# Update backend/.env
MONGO_URL="mongodb://classrag_app:<password>@localhost:27017/classroom_rag_db?authSource=classroom_rag_db"
```

### 3. Redis Password Protection

```bash
# Edit redis.conf
requirepass <strong-redis-password>

# Update backend/.env
REDIS_URL="redis://:<password>@localhost:6379/0"
CELERY_BROKER_URL="redis://:<password>@localhost:6379/0"
CELERY_RESULT_BACKEND="redis://:<password>@localhost:6379/1"
```

### 4. HTTPS Setup (Nginx + Let's Encrypt)

```bash
# Install certbot
sudo apt install certbot python3-certbot-nginx

# Get SSL certificate
sudo certbot --nginx -d yourdomain.com -d www.yourdomain.com

# Nginx config example
server {
    listen 443 ssl http2;
    server_name yourdomain.com;
    
    ssl_certificate /etc/letsencrypt/live/yourdomain.com/fullchain.pem;
    ssl_certificate_key /etc/letsencrypt/live/yourdomain.com/privkey.pem;
    
    # Frontend
    location / {
        proxy_pass http://localhost:3000;
        proxy_http_version 1.1;
        proxy_set_header Upgrade $http_upgrade;
        proxy_set_header Connection 'upgrade';
        proxy_set_header Host $host;
        proxy_cache_bypass $http_upgrade;
    }
    
    # Backend API
    location /api {
        proxy_pass http://localhost:8001;
        proxy_http_version 1.1;
        proxy_set_header X-Forwarded-For $proxy_add_x_forwarded_for;
        proxy_set_header X-Forwarded-Proto $scheme;
        proxy_set_header Host $host;
        
        # SSE streaming support
        proxy_buffering off;
        proxy_cache off;
        proxy_set_header Connection '';
        chunked_transfer_encoding off;
    }
}

# Redirect HTTP to HTTPS
server {
    listen 80;
    server_name yourdomain.com www.yourdomain.com;
    return 301 https://$server_name$request_uri;
}
```

### 5. Firewall Configuration

```bash
# UFW example
sudo ufw allow 22/tcp   # SSH
sudo ufw allow 80/tcp   # HTTP
sudo ufw allow 443/tcp  # HTTPS
sudo ufw enable
sudo ufw status
```

## Performance Optimization

### 1. Database Indexing

```javascript
// MongoDB indexes for query performance
db.users.createIndex({ "email": 1 }, { unique: true })
db.courses.createIndex({ "instructor_id": 1 })
db.enrollments.createIndex({ "student_email": 1, "course_id": 1 }, { unique: true })
db.enrollments.createIndex({ "course_id": 1 })
db.ingestion_jobs.createIndex({ "user_id": 1, "created_at": -1 })
db.query_logs.createIndex({ "timestamp": -1 })
db.query_logs.createIndex({ "user_id": 1, "timestamp": -1 })
db.conversations.createIndex({ "user_id": 1, "updated_at": -1 })
```

### 2. ChromaDB Optimization

```bash
# Ensure sufficient disk space for vector embeddings
df -h /app/backend/data/chroma

# Backup ChromaDB regularly
tar -czf chroma_backup_$(date +%Y%m%d).tar.gz backend/data/chroma/
```

### 3. Redis Configuration

```bash
# Edit redis.conf for production
maxmemory 1gb
maxmemory-policy allkeys-lru
save 900 1
save 300 10
save 60 10000
```

### 4. Celery Tuning

```bash
# Run multiple workers for high load
celery -A celery_app worker --concurrency=4 --loglevel=info

# Monitor worker status
celery -A celery_app inspect active
celery -A celery_app inspect stats
```

### 5. Rate Limiting Configuration

Already configured in `backend/.env`:
- Auth endpoints: 10 req/60s per IP (brute-force protection)
- Ask endpoints: 20 req/60s per user (LLM cost control)
- Ingest endpoints: 10 req/hour per user (processing quota)
- Jobs polling: 120 req/60s per user

Adjust as needed based on your user base and infrastructure.

## Monitoring & Observability

### 1. Health Checks

```bash
# Liveness check (simple alive test)
curl http://localhost:8001/api/health/live

# Readiness check (validates all dependencies)
curl http://localhost:8001/api/health/ready

# Basic health (vector store + DB status)
curl http://localhost:8001/api/health
```

**Setup automated monitoring:**
```bash
# Add to crontab for auto-restart on failure
*/5 * * * * curl -f http://localhost:8001/api/health/ready || systemctl restart classroomrag-backend
```

### 2. Prometheus Metrics

Access metrics at: `http://localhost:8001/api/metrics`

**Prometheus scrape config** (`prometheus.yml`):
```yaml
scrape_configs:
  - job_name: 'classroomrag'
    static_configs:
      - targets: ['localhost:8001']
    metrics_path: '/api/metrics'
    scrape_interval: 15s
```

**Key metrics to monitor:**
- `classrag_rag_queries_total`: Query volume
- `classrag_rag_retrieval_duration_seconds`: Retrieval performance
- `classrag_rag_generation_duration_seconds`: LLM latency
- `classrag_rate_limit_hits_total`: Rate limit violations
- `classrag_ingestion_jobs_total`: Background job health

### 3. Structured Logging

Logs are JSON-formatted with distributed tracing (X-Request-ID):

```bash
# Backend logs
tail -f /var/log/supervisor/backend.out.log | jq .

# Celery worker logs
tail -f /var/log/supervisor/celery.out.log | jq .

# Filter by event type
tail -f backend.out.log | jq 'select(.event == "rag_query")'

# Filter by request ID (trace a single request)
tail -f backend.out.log | jq 'select(.request_id == "abc-123")'
```

### 4. Error Tracking

Consider integrating Sentry for error tracking:

```bash
pip install sentry-sdk[fastapi]
```

Add to `server.py`:
```python
import sentry_sdk
sentry_sdk.init(
    dsn="your-sentry-dsn",
    traces_sample_rate=0.1,
)
```

## Backup and Recovery

### 1. MongoDB Backup

```bash
# Manual backup
mongodump --db classroom_rag_db --out /backup/mongodb/$(date +%Y%m%d)

# Restore from backup
mongorestore --db classroom_rag_db /backup/mongodb/20250126/classroom_rag_db/

# Automated daily backup script
cat > /usr/local/bin/backup_classroomrag.sh << 'EOF'
#!/bin/bash
BACKUP_DIR="/backup/classroomrag"
DATE=$(date +%Y%m%d)

mkdir -p $BACKUP_DIR
mongodump --db classroom_rag_db --out $BACKUP_DIR/mongo_$DATE
tar -czf $BACKUP_DIR/chroma_$DATE.tar.gz /app/backend/data/chroma/

# Keep only last 7 days
find $BACKUP_DIR -mtime +7 -delete
EOF

chmod +x /usr/local/bin/backup_classroomrag.sh

# Schedule with cron (daily at 2 AM)
0 2 * * * /usr/local/bin/backup_classroomrag.sh
```

### 2. ChromaDB Backup

```bash
# Backup vector database
tar -czf chroma_backup_$(date +%Y%m%d).tar.gz /app/backend/data/chroma/

# Restore
tar -xzf chroma_backup_20250126.tar.gz -C /app/backend/data/
```

### 3. Redis Persistence

Redis is configured with RDB snapshots (see `redis.conf`). 
Backup `/var/lib/redis/dump.rdb` regularly.

## Scaling Considerations

### Horizontal Scaling (Multi-Server)

1. **Load Balancer**: Nginx, HAProxy, or cloud load balancer
2. **Shared MongoDB**: Single MongoDB cluster (replica set recommended)
3. **Shared Redis**: Single Redis instance or Redis Cluster
4. **ChromaDB**: 
   - Option A: NFS-mounted shared storage (simple but slow)
   - Option B: Migrate to Qdrant or Weaviate (distributed vector DBs)
5. **Celery Workers**: Run multiple workers on separate servers

### Vertical Scaling (Single Server)

- Increase RAM for embedding model cache (4GB → 8GB+)
- Use SSD for faster disk I/O (MongoDB, ChromaDB, Redis)
- Add CPU cores for concurrent Celery workers
- Tune `worker_max_tasks_per_child` in `celery_app.py`

## Troubleshooting

### Backend won't start

```bash
# Check logs
tail -100 /var/log/supervisor/backend.err.log

# Common issues:
# 1. Port already in use
sudo lsof -i :8001
kill -9 <PID>

# 2. Missing dependencies
pip install -r backend/requirements.txt

# 3. MongoDB connection failure
mongo --eval "db.adminCommand('ping')"

# 4. Redis connection failure
redis-cli ping
```

### Celery worker issues

```bash
# Check worker logs
tail -100 /var/log/supervisor/celery.err.log

# Test Redis connection
redis-cli -u $REDIS_URL ping

# Purge stuck jobs
celery -A celery_app purge

# Restart worker
sudo supervisorctl restart celery
```

### Frontend won't build

```bash
# Check logs
tail -100 /var/log/supervisor/frontend.err.log

# Common issues:
# 1. Node modules missing
cd frontend && yarn install

# 2. Environment variable missing
cat frontend/.env  # Check REACT_APP_BACKEND_URL

# 3. Backend unreachable
curl http://localhost:8001/api/health
```

### Out of memory

```bash
# Check memory usage
free -h

# Add swap space
sudo fallocate -l 4G /swapfile
sudo chmod 600 /swapfile
sudo mkswap /swapfile
sudo swapon /swapfile
echo '/swapfile none swap sw 0 0' | sudo tee -a /etc/fstab

# Reduce embedding batch size in code or switch to smaller model
# EMBED_MODEL="all-MiniLM-L6-v2"  (default, 384 dims)
# EMBED_MODEL="paraphrase-MiniLM-L3-v2"  (smaller, 384 dims, faster)
```

### Rate limiting too strict

```bash
# Temporarily disable
echo 'RATE_LIMIT_ENABLED=false' >> backend/.env
sudo supervisorctl restart backend

# Or adjust limits
RATE_LIMIT_ASK_REQUESTS=50
RATE_LIMIT_ASK_WINDOW=60
```

## Operational Scripts

Convenient operational scripts in `/app/scripts/`:

```bash
# Restart all services
./scripts/restart.sh

# View logs
./scripts/logs.sh backend
./scripts/logs.sh celery

# Health check
./scripts/health-check.sh

# Deploy updates
./scripts/deploy.sh

# Backup
./scripts/backup.sh

# Restore from backup
./scripts/restore.sh <backup-date>
```

## Support & Documentation

- **Full Production Guide**: [DEPLOYMENT_PRODUCTION.md](DEPLOYMENT_PRODUCTION.md)
- **Deployment Checklist**: [DEPLOYMENT_CHECKLIST.md](DEPLOYMENT_CHECKLIST.md)
- **API Documentation**: http://localhost:8001/docs
- **Architecture Docs**: `/app/docs/`
- **GitHub Issues**: [repository-url]/issues

---

**For production deployments, always review [DEPLOYMENT_PRODUCTION.md](DEPLOYMENT_PRODUCTION.md) for complete configuration and best practices.**
