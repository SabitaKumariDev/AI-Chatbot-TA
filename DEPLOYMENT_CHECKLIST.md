# ClassroomRAG Production Deployment Checklist

This checklist ensures a successful production deployment of ClassroomRAG. Follow these steps in order.

## Pre-Deployment Checklist

### 1. Infrastructure Requirements

- [ ] Server provisioned (min 4GB RAM, 2 CPU cores, 10GB disk)
- [ ] Operating system: Ubuntu 22.04 LTS or compatible
- [ ] Docker installed (version 20.10+)
- [ ] Docker Compose installed (version 2.0+)
- [ ] Domain name registered and configured
- [ ] DNS A record points to server IP
- [ ] Firewall configured (ports 22, 80, 443 open)
- [ ] SSL certificate ready or Certbot installed

### 2. Repository Setup

- [ ] Repository cloned to server
- [ ] Navigate to `/app` directory
- [ ] All files present (run verification):
  ```bash
  ls -lh docker-compose.prod.yml .env.prod.example scripts/*.sh
  ```
- [ ] Scripts are executable:
  ```bash
  chmod +x scripts/*.sh
  ```

### 3. Environment Configuration

- [ ] Copy environment template:
  ```bash
  cp .env.prod.example .env.prod
  ```
- [ ] Generate JWT secret:
  ```bash
  openssl rand -hex 32
  ```
- [ ] Configure `.env.prod` with production values:
  - [ ] `MONGO_ROOT_PASSWORD` - Strong password (16+ chars)
  - [ ] `JWT_SECRET_KEY` - Generated secret from above
  - [ ] `EMERGENT_LLM_KEY` - Your Emergent universal key
  - [ ] `PROFESSOR_CODE` - Secure admin registration code
  - [ ] `PROFESSOR_EMAIL` - Admin email address
  - [ ] `PROFESSOR_PASSWORD` - Strong admin password (16+ chars)
  - [ ] `PROFESSOR_NAME` - Admin display name
  - [ ] `CORS_ORIGINS` - Your production domain (e.g., `https://yourdomain.com`)
  - [ ] `REACT_APP_BACKEND_URL` - Your backend URL (e.g., `https://api.yourdomain.com`)
  - [ ] `LOG_LEVEL` - Set to `INFO` for production
- [ ] Verify no placeholder values remain:
  ```bash
  grep "CHANGE_ME\|YOUR_KEY_HERE" .env.prod
  ```
  (Should return nothing)
- [ ] Set proper file permissions:
  ```bash
  chmod 600 .env.prod
  ```

### 4. Security Review

- [ ] All secrets are strong and unique
- [ ] CORS configured with specific domains (not `*`)
- [ ] Rate limits reviewed and appropriate
- [ ] MongoDB authentication enabled (automatic in docker-compose.prod.yml)
- [ ] Redis not exposed publicly (automatic in docker-compose.prod.yml)
- [ ] `.env.prod` not committed to version control
- [ ] `.gitignore` includes `.env.prod`

## Deployment Steps

### 5. Initial Deployment

- [ ] Run deployment script:
  ```bash
  ./scripts/deploy.sh
  ```
- [ ] Wait for all services to start (script waits automatically)
- [ ] Verify deployment completed successfully
- [ ] Check for any error messages in output

### 6. Health Verification

- [ ] Run comprehensive health check:
  ```bash
  ./scripts/health-check.sh
  ```
- [ ] Verify all services show "healthy" status:
  - [ ] Backend (liveness and readiness)
  - [ ] Frontend
  - [ ] MongoDB
  - [ ] Redis
  - [ ] Celery Worker
  - [ ] Metrics endpoint
- [ ] If any service unhealthy, check logs:
  ```bash
  ./scripts/logs.sh [service-name]
  ```

### 7. Functional Testing

- [ ] Access frontend at `http://localhost:3000`
- [ ] Backend API accessible at `http://localhost:8001`
- [ ] API documentation loads at `http://localhost:8001/docs`
- [ ] Metrics endpoint accessible at `http://localhost:8001/api/metrics`

#### Test Authentication
- [ ] Register a test user via frontend
- [ ] Login with test user
- [ ] Verify JWT token stored in browser localStorage
- [ ] Logout and login again

#### Test RAG Pipeline
- [ ] Create a workspace (as professor)
- [ ] Create a course in workspace
- [ ] Upload a test document (PDF, DOCX, or TXT)
- [ ] Verify ingestion job created
- [ ] Monitor job progress (should complete in <60s)
- [ ] Ask a question about uploaded content
- [ ] Verify answer with citations received

#### Test Persistence
- [ ] Restart all services:
  ```bash
  ./scripts/restart.sh
  ```
- [ ] Wait for services to be healthy
- [ ] Login with same test user (should work)
- [ ] Verify uploaded documents still present
- [ ] Verify conversation history preserved

### 8. Reverse Proxy Setup (Production)

- [ ] Install Nginx:
  ```bash
  sudo apt install nginx
  ```
- [ ] Configure Nginx (see `/app/DEPLOYMENT_PRODUCTION.md` for example config)
- [ ] Test Nginx configuration:
  ```bash
  sudo nginx -t
  ```
- [ ] Reload Nginx:
  ```bash
  sudo systemctl reload nginx
  ```
- [ ] Access application via domain (http://yourdomain.com)

### 9. SSL/TLS Setup

- [ ] Install Certbot:
  ```bash
  sudo apt install certbot python3-certbot-nginx
  ```
- [ ] Obtain SSL certificate:
  ```bash
  sudo certbot --nginx -d yourdomain.com
  ```
- [ ] Verify auto-renewal:
  ```bash
  sudo certbot renew --dry-run
  ```
- [ ] Test HTTPS access (https://yourdomain.com)

### 10. Backup Configuration

- [ ] Create backup directory:
  ```bash
  sudo mkdir -p /mnt/backups/classroomrag
  sudo chown $(whoami):$(whoami) /mnt/backups/classroomrag
  ```
- [ ] Test manual backup:
  ```bash
  ./scripts/backup.sh /mnt/backups/classroomrag
  ```
- [ ] Verify backup created:
  ```bash
  ls -lh /mnt/backups/classroomrag/
  ```
- [ ] Schedule automated backups (crontab):
  ```bash
  crontab -e
  # Add: 0 2 * * * /app/scripts/backup.sh /mnt/backups/classroomrag >> /var/log/classroomrag-backup.log 2>&1
  ```

### 11. Monitoring Setup (Optional)

- [ ] Start Prometheus:
  ```bash
  docker compose -f docker-compose.prod.yml --env-file .env.prod --profile monitoring up -d
  ```
- [ ] Access Prometheus at `http://localhost:9090`
- [ ] Verify ClassroomRAG metrics being scraped
- [ ] Configure Prometheus alerts (optional)
- [ ] Set up Grafana dashboards (optional)

## Post-Deployment Verification

### 12. Load Testing

- [ ] Install load testing tool (Apache Bench or k6)
- [ ] Test health endpoint:
  ```bash
  ab -n 1000 -c 10 http://localhost:8001/api/health/live
  ```
- [ ] Verify:
  - [ ] 0% failure rate
  - [ ] Average response time < 100ms
  - [ ] No memory leaks (check `docker stats`)

### 13. Security Validation

- [ ] Run security scan (optional):
  ```bash
  # Using tools like nikto, nmap, or OWASP ZAP
  ```
- [ ] Verify:
  - [ ] No default passwords in use
  - [ ] No sensitive data in logs
  - [ ] HTTPS enforced (if configured)
  - [ ] CORS headers correct
  - [ ] Rate limiting working

### 14. Disaster Recovery Test

- [ ] Create test backup:
  ```bash
  ./scripts/backup.sh /tmp/dr-test
  ```
- [ ] Upload test data (document + conversation)
- [ ] Stop all services:
  ```bash
  docker compose -f docker-compose.prod.yml down -v
  ```
- [ ] Restore from backup:
  ```bash
  ./scripts/restore.sh /tmp/dr-test
  ```
- [ ] Verify data restored successfully
- [ ] Document Recovery Time Objective (RTO) achieved

### 15. Monitoring & Alerting

- [ ] Configure health check monitoring:
  ```bash
  # Add to crontab for alerting
  */5 * * * * /app/scripts/health-check.sh || echo "ClassroomRAG unhealthy" | mail -s "ALERT" admin@yourdomain.com
  ```
- [ ] Set up log rotation:
  ```bash
  sudo nano /etc/logrotate.d/classroomrag
  ```
- [ ] Configure disk space alerts
- [ ] Set up uptime monitoring (UptimeRobot, Pingdom)

## Operational Readiness

### 16. Documentation

- [ ] Document server access credentials (securely)
- [ ] Document backup locations and schedules
- [ ] Create runbook for common incidents
- [ ] Document escalation procedures
- [ ] Update team wiki with deployment info

### 17. Team Training

- [ ] Train operations team on:
  - [ ] Deployment script usage
  - [ ] Health check interpretation
  - [ ] Log analysis
  - [ ] Backup/restore procedures
  - [ ] Common troubleshooting steps
- [ ] Conduct mock incident drill

### 18. Handoff

- [ ] Deployment documentation shared with team
- [ ] Admin credentials securely shared
- [ ] Backup locations documented
- [ ] Monitoring access configured
- [ ] On-call rotation established

## Production Launch

### 19. Soft Launch

- [ ] Deploy to production
- [ ] Enable for internal users only
- [ ] Monitor closely for 24-48 hours
- [ ] Gather feedback
- [ ] Fix any critical issues

### 20. Full Launch

- [ ] Announce availability
- [ ] Enable for all users
- [ ] Monitor metrics and logs
- [ ] Respond to user feedback
- [ ] Scale as needed

## Ongoing Maintenance

### 21. Daily Tasks

- [ ] Check health status:
  ```bash
  ./scripts/health-check.sh
  ```
- [ ] Review logs for errors:
  ```bash
  ./scripts/logs.sh backend | grep -i error
  ```
- [ ] Monitor disk space:
  ```bash
  df -h
  ```

### 22. Weekly Tasks

- [ ] Review backup integrity
- [ ] Check for security updates:
  ```bash
  sudo apt update && sudo apt list --upgradable
  ```
- [ ] Review metrics and performance
- [ ] Update documentation as needed

### 23. Monthly Tasks

- [ ] Test disaster recovery procedure
- [ ] Review and update rate limits
- [ ] Audit user access and permissions
- [ ] Update dependencies:
  ```bash
  # Backend
  cd backend && pip list --outdated
  # Frontend
  cd frontend && yarn outdated
  ```
- [ ] Performance optimization review

## Rollback Procedure

In case of deployment issues:

1. [ ] Identify issue from logs:
   ```bash
   ./scripts/logs.sh
   ```

2. [ ] If critical, stop affected service:
   ```bash
   docker compose -f docker-compose.prod.yml stop [service]
   ```

3. [ ] Restore from last known good backup:
   ```bash
   ./scripts/restore.sh /mnt/backups/classroomrag/[timestamp]
   ```

4. [ ] Restart services:
   ```bash
   ./scripts/restart.sh
   ```

5. [ ] Verify health:
   ```bash
   ./scripts/health-check.sh
   ```

6. [ ] Document incident and root cause

## Emergency Contacts

- [ ] Infrastructure Team: __________________
- [ ] Database Administrator: __________________
- [ ] Security Team: __________________
- [ ] On-Call Engineer: __________________
- [ ] Escalation Manager: __________________

## Sign-Off

- [ ] Deployment tested and verified
- [ ] Security review completed
- [ ] Monitoring configured
- [ ] Backups scheduled and tested
- [ ] Team trained and ready
- [ ] Documentation complete

**Deployment Lead**: ________________  
**Date**: ________________  
**Signature**: ________________

---

## Quick Reference Commands

```bash
# Deploy
./scripts/deploy.sh

# Health Check
./scripts/health-check.sh

# View Logs
./scripts/logs.sh [service]

# Restart Service
./scripts/restart.sh [service]

# Backup
./scripts/backup.sh /mnt/backups

# Restore
./scripts/restore.sh /mnt/backups/[timestamp]

# Stop All
docker compose -f docker-compose.prod.yml down

# Start All
docker compose -f docker-compose.prod.yml up -d

# View Containers
docker compose -f docker-compose.prod.yml ps

# Shell Access
docker compose -f docker-compose.prod.yml exec [service] bash
```

---

**Document Version**: 1.0  
**Last Updated**: 2025-01-08  
**Based on**: ClassroomRAG v1.0.0 (P4 Complete)
