# ClassroomRAG Deployment Guide

> **🚀 NEW: Production Deployment**  
> For production deployment with Docker Compose, see [DEPLOYMENT_PRODUCTION.md](DEPLOYMENT_PRODUCTION.md)  
> Complete guide with health checks, backup/restore, monitoring, and operational scripts.

---

## Local Development Setup

### Prerequisites
- Python 3.9+
- pip and virtualenv
- MongoDB (already running in template)
- 4GB+ RAM
- 2GB+ disk space

### Step-by-Step Setup

1. **Clone or navigate to project**
   ```bash
   cd /app
   ```

2. **Install Python dependencies**
   ```bash
   cd backend
   pip install -r requirements.txt
   ```

3. **Configure environment**
   ```bash
   # backend/.env is pre-configured
   # Review and adjust if needed:
   cat backend/.env
   ```

4. **Initialize vector store**
   ```bash
   # ChromaDB will auto-create on first run
   mkdir -p backend/data/chroma
   ```

5. **Start backend**
   ```bash
   cd backend
   uvicorn server:app --host 0.0.0.0 --port 8001 --reload
   ```

6. **Start Gradio frontend** (in new terminal)
   ```bash
   cd frontend
   python gradio_app.py
   ```

7. **Access application**
   - Gradio UI: http://localhost:7860
   - API Docs: http://localhost:8001/docs
   - Health Check: http://localhost:8001/api/health

## Production Deployment

### Option 1: Supervisor (Recommended for Single Server)

The Emergent platform template already uses supervisor:

```bash
# Services are auto-started
sudo supervisorctl status

# Restart services
sudo supervisorctl restart backend
sudo supervisorctl restart gradio

# View logs
tail -f /var/log/supervisor/backend.err.log
tail -f /var/log/supervisor/gradio.out.log
```

### Option 2: Docker (For Containerized Deployment)

**Note**: Qdrant Docker service in docker-compose.yml is optional since we use ChromaDB.

```bash
# Start MongoDB only (optional, already running in template)
docker-compose up -d mongodb

# Or use Docker for full stack
docker-compose up -d
```

### Option 3: Cloud Deployment (Hugging Face Spaces)

1. **Create Hugging Face Space**
   - Go to https://huggingface.co/spaces
   - Create new Space with Gradio SDK
   - Set to CPU Basic (free tier)

2. **Upload files**
   ```
   app.py (rename from gradio_app.py)
   backend/ (entire folder)
   requirements.txt (combine backend requirements)
   ```

3. **Configure environment**
   - In Space settings, add environment variables:
     ```
     MONGO_URL=<your-mongodb-atlas-url>
     JWT_SECRET_KEY=<random-secret-key>
     ```

4. **Adjust for Spaces**
   - Use MongoDB Atlas (free tier) instead of local MongoDB
   - Set REACT_APP_BACKEND_URL to Space URL

### Option 4: VPS Deployment (DigitalOcean, AWS, etc.)

1. **Server Setup**
   ```bash
   # Ubuntu 22.04 LTS recommended
   sudo apt update
   sudo apt install python3.9 python3-pip mongodb
   ```

2. **Clone and install**
   ```bash
   git clone <repo>
   cd classroom-rag
   pip install -r backend/requirements.txt
   ```

3. **Configure systemd services**
   ```bash
   # Create service files
   sudo nano /etc/systemd/system/classroomrag-backend.service
   sudo nano /etc/systemd/system/classroomrag-frontend.service
   
   # Enable and start
   sudo systemctl enable classroomrag-backend
   sudo systemctl enable classroomrag-frontend
   sudo systemctl start classroomrag-backend
   sudo systemctl start classroomrag-frontend
   ```

4. **Setup Nginx reverse proxy**
   ```nginx
   server {
       listen 80;
       server_name your-domain.com;
       
       location /api {
           proxy_pass http://localhost:8001;
       }
       
       location / {
           proxy_pass http://localhost:7860;
       }
   }
   ```

## Security Hardening

### 1. Environment Variables
```bash
# Generate strong JWT secret
openssl rand -hex 32

# Update backend/.env
JWT_SECRET_KEY="your-generated-secret-key"
CORS_ORIGINS="https://your-domain.com"
```

### 2. MongoDB Security
```bash
# Enable MongoDB authentication
mongo
> use admin
> db.createUser({
    user: "classroomrag",
    pwd: "strong-password",
    roles: ["readWrite"]
  })

# Update MONGO_URL in .env
MONGO_URL="mongodb://classroomrag:strong-password@localhost:27017/classroom_rag_db"
```

### 3. HTTPS Setup
```bash
# Install certbot
sudo apt install certbot python3-certbot-nginx

# Get SSL certificate
sudo certbot --nginx -d your-domain.com
```

### 4. Firewall
```bash
# Allow only necessary ports
sudo ufw allow 22/tcp  # SSH
sudo ufw allow 80/tcp  # HTTP
sudo ufw allow 443/tcp # HTTPS
sudo ufw enable
```

## Performance Optimization

### 1. Embedding Model Caching
```python
# Models are auto-cached in ~/.cache/huggingface/
# Ensure sufficient disk space
du -sh ~/.cache/huggingface/
```

### 2. Vector Store Optimization
```bash
# ChromaDB persists to disk
# Backup regularly
tar -czf chroma_backup.tar.gz backend/data/chroma/
```

### 3. MongoDB Indexing
```javascript
// Create indexes for better query performance
db.query_logs.createIndex({ "timestamp": -1 })
db.query_logs.createIndex({ "user_id": 1 })
db.documents.createIndex({ "uploaded_by": 1 })
```

### 4. Rate Limiting
```python
# Install slowapi
pip install slowapi

# Add to server.py
from slowapi import Limiter, _rate_limit_exceeded_handler
from slowapi.util import get_remote_address

limiter = Limiter(key_func=get_remote_address)
app.state.limiter = limiter
app.add_exception_handler(RateLimitExceeded, _rate_limit_exceeded_handler)

@limiter.limit("10/minute")
@api_router.post("/ask")
async def ask_question(...):
    ...
```

## Monitoring

### 1. Health Checks
```bash
# Setup cron job for health monitoring
crontab -e

# Add:
*/5 * * * * curl -f http://localhost:8001/api/health || systemctl restart classroomrag-backend
```

### 2. Log Monitoring
```bash
# Install logwatch
sudo apt install logwatch

# View logs
tail -f /var/log/supervisor/*.log
```

### 3. Resource Monitoring
```bash
# Install htop
sudo apt install htop

# Monitor in real-time
htop
```

## Backup and Recovery

### 1. Database Backup
```bash
# MongoDB backup
mongodump --db classroom_rag_db --out /backup/mongodb/

# Restore
mongorestore --db classroom_rag_db /backup/mongodb/classroom_rag_db/
```

### 2. Vector Store Backup
```bash
# ChromaDB backup
tar -czf chroma_$(date +%Y%m%d).tar.gz backend/data/chroma/

# Restore
tar -xzf chroma_20250107.tar.gz -C backend/data/
```

### 3. Automated Backups
```bash
# Create backup script
cat > /usr/local/bin/backup_classroomrag.sh << 'EOF'
#!/bin/bash
BACKUP_DIR="/backup/classroomrag"
DATE=$(date +%Y%m%d)

mkdir -p $BACKUP_DIR
mongodump --db classroom_rag_db --out $BACKUP_DIR/mongo_$DATE
tar -czf $BACKUP_DIR/chroma_$DATE.tar.gz backend/data/chroma/

# Keep only last 7 days
find $BACKUP_DIR -mtime +7 -delete
EOF

chmod +x /usr/local/bin/backup_classroomrag.sh

# Schedule daily
crontab -e
# Add: 0 2 * * * /usr/local/bin/backup_classroomrag.sh
```

## Scaling Considerations

### Horizontal Scaling
- Use load balancer (Nginx, HAProxy)
- Share MongoDB across instances
- Use shared storage for ChromaDB or switch to Qdrant cluster

### Vertical Scaling
- Increase RAM for better embedding cache
- Use SSD for faster disk I/O
- Add more CPU cores for concurrent requests

## Troubleshooting

### Backend won't start
```bash
# Check logs
tail -100 /var/log/supervisor/backend.err.log

# Common issues:
# 1. Port already in use
sudo lsof -i :8001

# 2. Missing dependencies
pip install -r backend/requirements.txt

# 3. MongoDB connection
mongo --eval "db.adminCommand('ping')"
```

### Gradio won't start
```bash
# Check logs
tail -100 /var/log/supervisor/gradio.err.log

# Common issues:
# 1. Can't reach backend
curl http://localhost:8001/api/health

# 2. Missing gradio
pip install gradio
```

### Out of memory
```bash
# Check memory usage
free -h

# Reduce embedding batch size in code
# Or add swap space
sudo fallocate -l 4G /swapfile
sudo chmod 600 /swapfile
sudo mkswap /swapfile
sudo swapon /swapfile
```

## Support

For issues and questions:
- GitHub Issues: <repository-url>/issues
- Documentation: /app/README.md
- API Docs: http://localhost:8001/docs
