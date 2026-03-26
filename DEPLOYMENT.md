# ifrs17 Project - Ubuntu Server Deployment Guide

This guide covers deploying the ifrs17 (Liquidity Risk Management) Django application on Ubuntu server using Gunicorn, Supervisor, and GitHub Actions for CI/CD.

## Table of Contents
1. [Server Prerequisites](#server-prerequisites)
2. [Server Setup](#server-setup)
3. [Application Deployment](#application-deployment)
4. [Gunicorn Configuration](#gunicorn-configuration)
5. [Supervisor Configuration](#supervisor-configuration)
6. [Nginx Configuration](#nginx-configuration)
7. [GitHub Actions CI/CD](#github-actions-cicd)
8. [SSL Certificate Setup](#ssl-certificate-setup)
9. [Monitoring and Maintenance](#monitoring-and-maintenance)

## Server Prerequisites

### System Requirements
- Ubuntu 20.04 LTS or later
- Minimum 2GB RAM (4GB recommended)
- 20GB+ disk space
- Python 3.8+
- PostgreSQL 12+

### Initial Server Setup

```bash
# Update system packages
sudo apt update && sudo apt upgrade -y

# Install essential packages
sudo apt install -y python3 python3-pip python3-venv python3-dev
sudo apt install -y postgresql postgresql-contrib
sudo apt install -y nginx supervisor
sudo apt install -y git curl wget
sudo apt install -y build-essential libpq-dev

# Install Node.js and npm
curl -fsSL https://deb.nodesource.com/setup_lts.x | sudo -E bash -
sudo apt install -y nodejs

# Verify installation
node --version
npm --version
```

## Server Setup

### 1. Create Application User

```bash
# Create a dedicated user for the application
sudo adduser ifrs17
sudo usermod -aG sudo ifrs17

# Switch to the application user
sudo su - ifrs17
```

### 2. PostgreSQL Database Setup

```bash
# Switch to postgres user
sudo -u postgres psql

# Create database and user
CREATE DATABASE ifrs17_project;
CREATE USER ifrs17_user WITH PASSWORD 'your_secure_password';
ALTER ROLE ifrs17_user SET client_encoding TO 'utf8';
ALTER ROLE ifrs17_user SET default_transaction_isolation TO 'read committed';
ALTER ROLE ifrs17_user SET timezone TO 'UTC';

# Grant database privileges
GRANT ALL PRIVILEGES ON DATABASE ifrs17_project TO ifrs17_user;

# Connect to the database to grant schema privileges
\c ifrs17_project

# Grant schema privileges
GRANT ALL ON SCHEMA public TO ifrs17_user;
GRANT CREATE ON SCHEMA public TO ifrs17_user;
ALTER DEFAULT PRIVILEGES IN SCHEMA public GRANT ALL ON TABLES TO ifrs17_user;
ALTER DEFAULT PRIVILEGES IN SCHEMA public GRANT ALL ON SEQUENCES TO ifrs17_user;

# Make ifrs17_user the owner of the database (alternative approach)
ALTER DATABASE ifrs17_project OWNER TO ifrs17_user;

\q
```

### 3. Directory Structure

```bash
# Create application directories
sudo mkdir -p /var/www/ifrs17_multitenant
sudo mkdir -p /var/log/ifrs17_multitenant
sudo mkdir -p /etc/ifrs17_multitenant

# Set ownership
sudo chown -R ifrs17:ifrs17 /var/www/ifrs17_multitenant
sudo chown -R ifrs17:ifrs17 /var/log/ifrs17_multitenant
```

## Application Deployment

### 1. Clone Repository

```bash
cd /var/www/ifrs17_multitenant
git clone https://github.com/yourusername/ifrs17_multitenant_project.git .
```

### 2. Python Virtual Environment

```bash
# Create virtual environment
python3 -m venv venv
source venv/bin/activate

# Install dependencies
pip install --upgrade pip
pip install -r requirements.txt
pip install gunicorn psycopg2-binary
```

### 3. Environment Configuration

Create environment file:

```bash
sudo nano /etc/ifrs17_multitenant/.env
```

```env
# Django Settings
DEBUG=False
SECRET_KEY=your_very_secure_secret_key_here
ALLOWED_HOSTS=your-ifrs17-domain.com,www.your-ifrs17-domain.com,server-ip
TIME_ZONE=UTC

# Database Configuration
DB_NAME=ifrs17_multitenant
DB_USER=ifrs17_user
DB_PASSWORD=your_secure_password
DB_HOST=localhost
DB_PORT=5432

# Static Files
STATIC_ROOT=/var/www/ifrs17_multitenant/staticfiles
MEDIA_ROOT=/var/www/ifrs17_multitenant/media

# Email Configuration (if needed)
EMAIL_HOST=smtp.gmail.com
EMAIL_PORT=587
EMAIL_USE_TLS=True
EMAIL_HOST_USER=your-email@gmail.com
EMAIL_HOST_PASSWORD=your-app-password

# Security Settings
SECURE_SSL_REDIRECT=True
SECURE_PROXY_SSL_HEADER=('HTTP_X_FORWARDED_PROTO', 'https')
SESSION_COOKIE_SECURE=True
CSRF_COOKIE_SECURE=True

# ifrs17_multitenant Specific Settings
LIQUIDITY_BUFFER_THRESHOLD=0.15
RISK_TOLERANCE_LEVEL=medium
REPORTING_FREQUENCY=daily
```

### 4. Django Setup

```bash
# Load environment variables
export $(cat /etc/ifrs17_multitenant/.env | xargs)

# Run migrations
python manage.py migrate

# Collect static files
python manage.py collectstatic --noinput

# Create superuser
python manage.py createsuperuser
```

## Gunicorn Configuration

**Note on Timeout Settings**: The timeout is set to 2400 seconds (40 minutes) to allow for long-running requests. If you need different timeout values, adjust both the Gunicorn timeout and Nginx proxy timeouts accordingly. The Nginx timeouts should always be equal to or greater than the Gunicorn timeout.

### 1. Create Gunicorn Configuration

```bash
sudo nano /etc/ifrs17_multitenant/gunicorn.conf.py
```

```python
# Gunicorn configuration file
import multiprocessing

# Server socket
bind = "127.0.0.1:8001"
backlog = 2048

# Worker processes
workers = multiprocessing.cpu_count() * 2 + 1
worker_class = "sync"
worker_connections = 1000
timeout = 2400  # 40 minutes - allows long-running requests (adjust as needed)
keepalive = 2

# Restart workers after this many requests
max_requests = 1000
max_requests_jitter = 50

# Logging
accesslog = "/var/log/ifrs17_multitenant/gunicorn_access.log"
errorlog = "/var/log/ifrs17_multitenant/gunicorn_error.log"
loglevel = "info"

# Process naming
proc_name = "ifrs17_multitenant"

# Server mechanics
daemon = False
pidfile = "/var/run/ifrs17_multitenant/gunicorn.pid"
user = "ifrs17_multitenant"
group = "ifrs17_multitenant"
tmp_upload_dir = None

# SSL (if terminating SSL at Gunicorn level)
# keyfile = "/path/to/keyfile"
# certfile = "/path/to/certfile"
```

### 2. Create Necessary Directories

```bash
# Create necessary directories
sudo mkdir -p /var/log/ifrs17_multitenant
sudo mkdir -p /var/run/ifrs17_multitenant
sudo chown ifrs17:ifrs17 /var/log/ifrs17_multitenant
sudo chown ifrs17:ifrs17 /var/run/ifrs17_multitenant
sudo chmod 755 /var/log/ifrs17_multitenant
sudo chmod 755 /var/run/ifrs17_multitenant
```

## Supervisor Configuration

### 1. Create Supervisor Configuration

```bash
sudo nano /etc/supervisor/conf.d/ifrs17_multitenant.conf
```

```ini
[program:ifrs17_multitenant]
command=/var/www/ifrs17_multitenant/venv/bin/gunicorn ifrs17_multitenant.wsgi:application --name ifrs17_multitenant --workers 3 --user=ifrs17 --group=ifrs17 --bind=unix:/var/run/ifrs17_multitenant/gunicorn.sock --timeout=2400 --log-level=debug --log-file=/var/log/ifrs17_multitenant/gunicorn.log
user=ifrs17
directory=/var/www/ifrs17_multitenant
autostart=true
autorestart=true
redirect_stderr=true
stdout_logfile=/var/log/ifrs17_multitenant/supervisor.log
stdout_logfile_maxbytes=50MB
stdout_logfile_backups=10
environment=PATH="/usr/local/sbin:/usr/local/bin:/usr/sbin:/usr/bin:/sbin:/bin:/var/www/ifrs17_multitenant/venv/bin",DJANGO_SETTINGS_MODULE="ifrs17_multitenant.settings"
```

### 2. Update Supervisor

```bash
# Update supervisor configuration
sudo supervisorctl reread
sudo supervisorctl update

# Start the application
sudo supervisorctl start ifrs17_multitenant

# Check status
sudo supervisorctl status ifrs17_multitenant
```

## Nginx Configuration

### 1. Create Initial HTTP-Only Configuration

**IMPORTANT**: Start with HTTP-only configuration first, then add SSL after obtaining certificates.

```bash
sudo nano /etc/nginx/sites-available/ifrs17
```

```nginx
upstream ifrs17_app {
    server unix:/var/run/ifrs17_multitenant/gunicorn.sock fail_timeout=0;
}

# Initial HTTP-only configuration
server {
    listen 80;
    server_name your-ifrs17-domain.com www.your-ifrs17-domain.com;

    client_max_body_size 100M;
    
    access_log /var/log/nginx/ifrs17_multitenant_access.log;
    error_log /var/log/nginx/ifrs17_multitenant_error.log;

    location /static/ {
        alias /var/www/ifrs17_multitenant/staticfiles/;
        expires 1y;
        add_header Cache-Control "public, immutable";
    }

    location /media/ {
        alias /var/www/ifrs17_multitenant/media/;
        expires 1y;
        add_header Cache-Control "public";
    }

    location / {
        proxy_set_header X-Forwarded-For $proxy_add_x_forwarded_for;
        proxy_set_header X-Forwarded-Proto $scheme;
        proxy_set_header Host $http_host;
        proxy_redirect off;
        proxy_pass http://ifrs17_app;
        
        # Timeout settings (must be >= Gunicorn timeout)
        proxy_connect_timeout 2400s;  # 40 minutes
        proxy_send_timeout 2400s;     # 40 minutes
        proxy_read_timeout 2400s;     # 40 minutes
    }

    # Health check endpoint
    location /health/ {
        access_log off;
        proxy_pass http://ifrs17_app;
    }
}
```

### 2. Enable Site and Test

```bash
# Enable the site
sudo ln -s /etc/nginx/sites-available/ifrs17_multitenant /etc/nginx/sites-enabled/

# Remove default site if it exists
sudo rm -f /etc/nginx/sites-enabled/default

# Test nginx configuration
sudo nginx -t

# If test passes, restart nginx
sudo systemctl restart nginx

# Check nginx status
sudo systemctl status nginx
```

### 3. Verify HTTP Setup Works

```bash
# Test that your application is accessible via HTTP
curl -I http://your-ifrs17_multitenant-domain.com

# Check if Gunicorn socket is working
sudo ls -la /var/run/ifrs17_multitenant/gunicorn.sock
```

## GitHub Actions CI/CD

### 1. Create GitHub Actions Workflow

Create `.github/workflows/deploy.yml`:

```yaml
name: Deploy ifrs17_multitenant Project to Ubuntu Server

on:
  push:
    branches: [ main, production ]
  pull_request:
    branches: [ main ]

jobs:
  test:
    runs-on: ubuntu-latest
    
    services:
      postgres:
        image: postgres:13
        env:
          POSTGRES_PASSWORD: postgres
          POSTGRES_DB: test_ifrs17_multitenant
        options: >-
          --health-cmd pg_isready
          --health-interval 10s
          --health-timeout 5s
          --health-retries 5

    steps:
    - uses: actions/checkout@v3
    
    - name: Set up Python
      uses: actions/setup-python@v4
      with:
        python-version: '3.9'
    
    - name: Install dependencies
      run: |
        python -m pip install --upgrade pip
        pip install -r requirements.txt
        pip install psycopg2-binary
    
    - name: Run tests
      env:
        DATABASE_URL: postgres://postgres:postgres@localhost:5432/test_ifrs17
      run: |
        python manage.py test

  deploy:
    needs: test
    runs-on: ubuntu-latest
    if: github.ref == 'refs/heads/main' && github.event_name == 'push'
    
    steps:
    - name: Deploy to server
      uses: appleboy/ssh-action@v0.1.5
      with:
        host: ${{ secrets.HOST }}
        username: ${{ secrets.USERNAME }}
        key: ${{ secrets.SSH_KEY }}
        script: |
          cd /var/www/ifrs17
          git pull origin main
          source venv/bin/activate
          pip install -r requirements.txt
          export $(cat /etc/ifrs17/.env | xargs)
          python manage.py migrate
          python manage.py collectstatic --noinput
          sudo supervisorctl restart ifrs17_project
          sudo systemctl reload nginx
```

### 2. GitHub Secrets Configuration

Add these secrets to your GitHub repository:
- `HOST`: Your server IP address
- `USERNAME`: SSH username (ifrs17)
- `SSH_KEY`: Private SSH key for authentication

### 3. SSH Key Setup

On your server:

```bash
# Generate SSH key pair
ssh-keygen -t rsa -b 4096 -C "github-actions"

# Add public key to authorized_keys
cat ~/.ssh/id_rsa.pub >> ~/.ssh/authorized_keys

# Copy private key content for GitHub secrets
cat ~/.ssh/id_rsa
```

## SSL Certificate Setup

### 1. Install Certbot

```bash
sudo apt install certbot python3-certbot-nginx
```

### 2. Obtain SSL Certificate

**IMPORTANT**: Make sure your domain is pointing to your server and HTTP is working first.

```bash
# Get certificate using nginx plugin (recommended)
sudo certbot --nginx -d your-ifrs17-domain.com -d www.your-ifrs17-domain.com
```

### 3. Update Nginx Configuration for HTTPS

After obtaining the certificate, update your Nginx configuration:

```bash
sudo nano /etc/nginx/sites-available/ifrs17
```

Replace the content with the HTTPS-enabled version:

```nginx
upstream ifrs17_app {
    server unix:/var/run/ifrs17_multitenant/gunicorn.sock fail_timeout=0;
}

# Redirect HTTP to HTTPS
server {
    listen 80;
    server_name your-ifrs17-domain.com www.your-ifrs17-domain.com;
    return 301 https://$server_name$request_uri;
}

# HTTPS server block
server {
    listen 443 ssl http2;
    server_name your-ifrs17-domain.com www.your-ifrs17-domain.com;

    # SSL Configuration
    ssl_certificate /etc/letsencrypt/live/your-ifrs17-domain.com/fullchain.pem;
    ssl_certificate_key /etc/letsencrypt/live/your-ifrs17-domain.com/privkey.pem;
    
    # SSL Security Settings
    ssl_protocols TLSv1.2 TLSv1.3;
    ssl_ciphers ECDHE-RSA-AES256-GCM-SHA512:DHE-RSA-AES256-GCM-SHA512:ECDHE-RSA-AES256-GCM-SHA384:DHE-RSA-AES256-GCM-SHA384;
    ssl_prefer_server_ciphers off;
    ssl_session_cache shared:SSL:10m;
    ssl_session_timeout 10m;

    # Security Headers
    add_header X-Frame-Options DENY;
    add_header X-Content-Type-Options nosniff;
    add_header X-XSS-Protection "1; mode=block";
    add_header Strict-Transport-Security "max-age=31536000; includeSubDomains" always;

    client_max_body_size 100M;
    
    access_log /var/log/nginx/ifrs17_access.log;
    error_log /var/log/nginx/ifrs17_error.log;

    location /static/ {
        alias /var/www/ifrs17/staticfiles/;
        expires 1y;
        add_header Cache-Control "public, immutable";
    }

    location /media/ {
        alias /var/www/ifrs17/media/;
        expires 1y;
        add_header Cache-Control "public";
    }

    location / {
        proxy_set_header X-Forwarded-For $proxy_add_x_forwarded_for;
        proxy_set_header X-Forwarded-Proto $scheme;
        proxy_set_header Host $http_host;
        proxy_redirect off;
        proxy_pass http://ifrs17_app;
        
        # Timeout settings (must be >= Gunicorn timeout)
        proxy_connect_timeout 2400s;  # 40 minutes
        proxy_send_timeout 2400s;     # 40 minutes
        proxy_read_timeout 2400s;     # 40 minutes
    }

    # Health check endpoint
    location /health/ {
        access_log off;
        proxy_pass http://ifrs17_app;
    }
}
```

### 4. Test and Reload Nginx

```bash
# Test nginx configuration
sudo nginx -t

# If test passes, reload nginx
sudo systemctl reload nginx

# Verify HTTPS is working
curl -I https://your-ifrs17-domain.com
```

### 5. Auto-renewal Setup

```bash
# Test automatic renewal
sudo certbot renew --dry-run

# Add to crontab for automatic renewal
sudo crontab -e

# Add this line for automatic renewal (runs twice daily)
0 12 * * * /usr/bin/certbot renew --quiet
```

### 6. Certificate Renewal Issues

#### Error: "None of the preferred challenges are supported by the selected plugin"

If you encounter the error:
```
Failed to renew certificate ifrs17.capessozim.com-0001 with error: None of the preferred challenges are supported by the selected plugin
```

**Solution 1: Use Standalone Plugin for Renewal**

```bash
# Stop nginx temporarily
sudo systemctl stop nginx

# Renew certificate using standalone plugin
sudo certbot renew --standalone --preferred-challenges http

# Start nginx again
sudo systemctl start nginx
```

**Solution 2: Use Webroot Plugin (Recommended for Production)**

```bash
# Renew with webroot plugin (doesn't require stopping nginx)
sudo certbot renew --webroot -w /var/www/html --preferred-challenges http

# Or if using a different webroot
sudo certbot renew --webroot -w /var/www/ifrs17_multitenant/static --preferred-challenges http
```

**Solution 3: Force Renewal with Specific Plugin**

```bash
# Check current certificate details
sudo certbot certificates

# Renew specific certificate with standalone plugin
sudo certbot renew --cert-name ifrs17.capessozim.com-0001 --standalone --preferred-challenges http

# Or with nginx plugin (if nginx is running and accessible)
sudo certbot renew --cert-name ifrs17.capessozim.com-0001 --nginx --preferred-challenges http
```

**Solution 4: Update Certificate Configuration**

```bash
# Edit certificate configuration
sudo nano /etc/letsencrypt/renewal/ifrs17.capessozim.com-0001.conf

# Change the authenticator from nginx to standalone or webroot
# Look for lines like:
# authenticator = nginx
# Change to:
# authenticator = standalone
# OR
# authenticator = webroot
# webroot_path = /var/www/html

# Then try renewal again
sudo certbot renew --cert-name ifrs17.capessozim.com-0001
```

**Solution 5: Manual Renewal with HTTP Challenge**

```bash
# Stop nginx
sudo systemctl stop nginx

# Renew manually with standalone
sudo certbot certonly --standalone -d ifrs17.capessozim.com --preferred-challenges http

# Start nginx
sudo systemctl start nginx

# Reload nginx to use new certificate
sudo systemctl reload nginx
```

**Solution 6: Fix Nginx Plugin Issue**

If you want to use nginx plugin, ensure:
```bash
# Check nginx is running
sudo systemctl status nginx

# Check nginx configuration is valid
sudo nginx -t

# Check if certbot can access nginx
sudo certbot --nginx --dry-run -d ifrs17.capessozim.com
```

#### Error: "Client with the currently selected authenticator does not support any combination of challenges that will satisfy the CA. You may need to use an authenticator plugin that can do challenges over DNS."

This error occurs when renewing **wildcard certificates** (e.g., `*.ifrs17.capessozim.com`). Wildcard certificates **require DNS-01 challenge**, not HTTP-01.

**Solution 1: Install DNS Plugin (Recommended)**

```bash
# Install certbot DNS plugin for your DNS provider
# For Cloudflare:
sudo apt install python3-certbot-dns-cloudflare

# For Route53 (AWS):
sudo apt install python3-certbot-dns-route53

# For DigitalOcean:
sudo apt install python3-certbot-dns-digitalocean

# For Google Cloud DNS:
sudo apt install python3-certbot-dns-google

# For other providers, check: https://certbot.eff.org/docs/using.html#dns-plugins
```

**Solution 2: Manual DNS Challenge Renewal**

```bash
# Renew with manual DNS challenge (you'll need to add TXT records manually)
sudo certbot certonly --manual --preferred-challenges dns -d ifrs17.capessozim.com -d *.ifrs17.capessozim.com

# Follow the prompts to add the required TXT record to your DNS
# Example: _acme-challenge.ifrs17.capessozim.com TXT "your-challenge-string"
```

**Solution 3: Update Renewal Config for DNS Challenge**

```bash
# Edit the renewal configuration
sudo nano /etc/letsencrypt/renewal/ifrs17.capessozim.com-0001.conf

# Add or update these lines:
# authenticator = dns-cloudflare
# dns_cloudflare_api_token = YOUR_API_TOKEN
# OR
# authenticator = manual
# preferred_challenges = dns

# Then renew
sudo certbot renew --cert-name ifrs17.capessozim.com-0001
```

**Solution 4: Configure DNS Plugin with Credentials**

For Cloudflare example:
```bash
# Create credentials file
sudo mkdir -p /etc/letsencrypt
sudo nano /etc/letsencrypt/cloudflare.ini

# Add your Cloudflare API token:
# dns_cloudflare_api_token = YOUR_CLOUDFLARE_API_TOKEN

# Secure the file
sudo chmod 600 /etc/letsencrypt/cloudflare.ini

# Update renewal config
sudo nano /etc/letsencrypt/renewal/ifrs17.capessozim.com-0001.conf

# Add:
# authenticator = dns-cloudflare
# dns_cloudflare_credentials = /etc/letsencrypt/cloudflare.ini

# Test renewal
sudo certbot renew --cert-name ifrs17.capessozim.com-0001 --dry-run
```

**Solution 4a: Fix Cloudflare Zone ID Error**

If you get the error:
```
Unable to determine zone_id for ifrs17.capessozim.com using zone names: ['ifrs17.capessozim.com', 'capessozim.com', 'com']
```

**Fix 1: Verify Zone Name in Cloudflare**

```bash
# Check what zones are available in your Cloudflare account
# The zone name should match exactly what's in Cloudflare

# Common issue: Zone might be 'capessozim.com' not 'ifrs17.capessozim.com'
# Update the renewal config to use the correct zone
sudo nano /etc/letsencrypt/renewal/ifrs17.capessozim.com-0001.conf

# Add or update:
# dns_cloudflare_zone = capessozim.com
# (Use the root domain, not the subdomain)
```

**Fix 2: Use Global API Key Instead of Token**

```bash
# Edit credentials file
sudo nano /etc/letsencrypt/cloudflare.ini

# Use Global API Key and Email instead of token:
# dns_cloudflare_email = your-email@example.com
# dns_cloudflare_api_key = YOUR_GLOBAL_API_KEY

# Secure the file
sudo chmod 600 /etc/letsencrypt/cloudflare.ini

# Test renewal
sudo certbot renew --cert-name ifrs17.capessozim.com-0001 --dry-run
```

**Fix 3: Specify Zone Explicitly in Renewal Config**

```bash
# Edit renewal config
sudo nano /etc/letsencrypt/renewal/ifrs17.capessozim.com-0001.conf

# Add explicit zone configuration:
# dns_cloudflare_zone = capessozim.com
# (The root domain in Cloudflare, not the subdomain)

# Also ensure authenticator is set:
# authenticator = dns-cloudflare
# dns_cloudflare_credentials = /etc/letsencrypt/cloudflare.ini

# Test renewal
sudo certbot renew --cert-name ifrs17.capessozim.com-0001 --dry-run
```

**Fix 4: Verify API Token Permissions**

Your Cloudflare API token needs:
- **Zone** permissions: `Zone:Read` and `DNS:Edit`
- **Zone Resources**: Include the zone `capessozim.com` (or `ifrs17.capessozim.com` if that's the actual zone)

```bash
# Test if your token can access the zone
# Install cloudflare CLI tool (optional)
pip3 install cloudflare

# Or verify in Cloudflare dashboard:
# 1. Go to Cloudflare Dashboard
# 2. My Profile > API Tokens
# 3. Check token permissions include DNS:Edit for the zone
```

**Fix 5: Re-obtain Certificate with Correct Zone**

```bash
# Revoke current certificate
sudo certbot revoke --cert-path /etc/letsencrypt/live/ifrs17.capessozim.com-0001/cert.pem

# Delete the certificate
sudo certbot delete --cert-name ifrs17.capessozim.com-0001

# Re-obtain with explicit zone specification
sudo certbot certonly \
  --dns-cloudflare \
  --dns-cloudflare-credentials /etc/letsencrypt/cloudflare.ini \
  --dns-cloudflare-propagation-seconds 60 \
  -d ifrs17.capessozim.com \
  -d *.ifrs17.capessozim.com \
  --preferred-challenges dns

# If zone detection still fails, specify it explicitly:
sudo certbot certonly \
  --dns-cloudflare \
  --dns-cloudflare-credentials /etc/letsencrypt/cloudflare.ini \
  --dns-cloudflare-zone capessozim.com \
  -d ifrs17.capessozim.com \
  -d *.ifrs17.capessozim.com \
  --preferred-challenges dns
```

**Solution 5: Use Certbot Hook Scripts for DNS**

```bash
# Create a DNS hook script
sudo nano /etc/letsencrypt/renewal-hooks/deploy/dns-hook.sh

# Add script to update DNS (example for Cloudflare API):
#!/bin/bash
# Your DNS update script here
# This will be called during certificate renewal

# Make executable
sudo chmod +x /etc/letsencrypt/renewal-hooks/deploy/dns-hook.sh

# Update renewal config to use manual authenticator with hooks
sudo nano /etc/letsencrypt/renewal/ifrs17.capessozim.com-0001.conf
# authenticator = manual
# manual_auth_hook = /etc/letsencrypt/renewal-hooks/deploy/dns-hook.sh
```

**Solution 6: Switch to Non-Wildcard Certificate (If Wildcard Not Required)**

If you don't actually need a wildcard certificate, you can obtain separate certificates:

```bash
# Revoke the wildcard certificate (optional)
sudo certbot revoke --cert-path /etc/letsencrypt/live/ifrs17.capessozim.com-0001/cert.pem

# Obtain new non-wildcard certificate
sudo certbot --nginx -d ifrs17.capessozim.com -d www.ifrs17.capessozim.com

# This will use HTTP-01 challenge and can auto-renew easily
```

**Update Crontab for DNS Renewal**

If using DNS plugin:
```bash
sudo crontab -e

# For DNS-based renewal (no nginx restart needed)
0 12 * * * /usr/bin/certbot renew --quiet
```

**Important Notes for Wildcard Certificates:**
- Wildcard certificates (`*.domain.com`) **always require DNS-01 challenge**
- DNS-01 challenge requires access to your DNS provider's API
- Automatic renewal works best with DNS plugins configured
- Manual DNS challenge requires manual intervention each renewal

## Monitoring and Maintenance

### 1. Log Rotation

```bash
sudo nano /etc/logrotate.d/ifrs17_multitenant
```

```
/var/log/ifrs17/*.log {
    daily
    missingok
    rotate 52
    compress
    delaycompress
    notifempty
    create 644 ifrs17 ifrs17
    postrotate
        supervisorctl restart ifrs17_project
    endscript
}
```

### 2. Backup Script

```bash
sudo nano /usr/local/bin/backup_ifrs17.sh
```

```bash
#!/bin/bash

BACKUP_DIR="/var/backups/ifrs17"
DATE=$(date +%Y%m%d_%H%M%S)

# Create backup directory
mkdir -p $BACKUP_DIR

# Database backup
pg_dump -U ifrs17_user -h localhost ifrs17_project > $BACKUP_DIR/db_backup_$DATE.sql

# Application files backup
tar -czf $BACKUP_DIR/app_backup_$DATE.tar.gz -C /var/www ifrs17

# Keep only last 7 days of backups
find $BACKUP_DIR -name "*.sql" -mtime +7 -delete
find $BACKUP_DIR -name "*.tar.gz" -mtime +7 -delete
```

```bash
# Make executable and add to cron
chmod +x /usr/local/bin/backup_ifrs17.sh

# Add to crontab for daily backups at 2 AM
sudo crontab -e
0 2 * * * /usr/local/bin/backup_ifrs17.sh
```

### 3. Health Check Script

```bash
sudo nano /usr/local/bin/health_check_ifrs17.sh
```

```bash
#!/bin/bash

# Check if application is responding
if ! curl -f http://localhost:8001/health/ > /dev/null 2>&1; then
    echo "ifrs17 Application not responding, restarting..."
    supervisorctl restart ifrs17_project
    
    # Send notification (configure with your preferred method)
    # mail -s "ifrs17 App Restarted" admin@your-ifrs17-domain.com < /dev/null
fi
```

### 4. Monitoring Commands

```bash
# Check application status
sudo supervisorctl status ifrs17_multitenant

# View application logs
sudo tail -f /var/log/ifrs17_multitenant/supervisor.log
sudo tail -f /var/log/ifrs17_multitenant/gunicorn.log

# Check nginx status
sudo systemctl status nginx

# View nginx logs
sudo tail -f /var/log/nginx/ifrs17_access.log
sudo tail -f /var/log/nginx/ifrs17_error.log

# Check database connections
sudo -u postgres psql -c "SELECT * FROM pg_stat_activity WHERE datname='ifrs17_project';"
```

## Troubleshooting

### Common Issues

1. **SSL Certificate Loading Errors**
   
   If you encounter errors like:
   ```
   cannot load certificate "/etc/letsencrypt/live/your-ifrs17-domain.com/fullchain.pem": BIO_new_file() failed
   nginx: configuration file /etc/nginx/nginx.conf test failed
   ```
   
   **Solution**: This happens when Nginx tries to load SSL certificates that don't exist yet.
   
   ```bash
   # Step 1: Remove SSL configuration temporarily
   sudo nano /etc/nginx/sites-available/ifrs17
   
   # Use the HTTP-only configuration (see section above)
   # Remove all SSL-related lines
   
   # Step 2: Test and restart nginx
   sudo nginx -t
   sudo systemctl restart nginx
   
   # Step 3: Verify HTTP works first
   curl -I http://your-ifrs17-domain.com
   
   # Step 4: Then obtain SSL certificate
   sudo certbot --nginx -d your-ifrs17-domain.com -d www.your-ifrs17-domain.com
   
   # Step 5: Certbot will automatically update your nginx config
   sudo nginx -t
   sudo systemctl reload nginx
   ```

2. **Gunicorn Socket Connection Errors**
   
   If you encounter errors like:
   ```
   connect() to unix:/var/run/ifrs17_multitenant/gunicorn.sock failed (2: No such file or directory) while connecting to upstream
   ```
   
   **Solution**: This happens when Gunicorn isn't running or the socket file doesn't exist.
   
   ```bash
   # Step 1: Check if Gunicorn is running
   sudo supervisorctl status ifrs17_multitenant
   
   # Step 2: Check if socket directory exists
   ls -la /var/run/ifrs17_multitenant/
   
   # Step 3: If directory doesn't exist, create it
   sudo mkdir -p /var/run/ifrs17_multitenant
   sudo chown ifrs17:ifrs17 /var/run/ifrs17_multitenant
   
   # Step 4: Check Gunicorn logs for errors
   sudo tail -f /var/log/ifrs17_multitenant/supervisor.log
   sudo tail -f /var/log/ifrs17_multitenant/gunicorn.log
   
   # Step 5: Restart Gunicorn service
   sudo supervisorctl restart ifrs17_project
   
   # Step 6: Verify socket file is created
   ls -la /var/run/ifrs17_multitenant/gunicorn.sock
   
   # Step 7: If still failing, check Supervisor configuration
   sudo nano /etc/supervisor/conf.d/ifrs17_multitenant.conf
   
   # Step 8: Test Gunicorn manually (for debugging)
   sudo -u ifrs17 bash
   cd /var/www/ifrs17_multitenant
   source venv/bin/activate
   export DJANGO_SETTINGS_MODULE=ifrs17_project.settings
   gunicorn --bind unix:/var/run/ifrs17_multitenant/gunicorn.sock ifrs17_project.wsgi:application
   ```

3. **Permission Errors**
   ```bash
   sudo chown -R ifrs17:ifrs17 /var/www/ifrs17_multitenant
   sudo chmod -R 755 /var/www/ifrs17_multitenant
   ```

4. **Database Connection Issues**
   ```bash
   # Check PostgreSQL status
   sudo systemctl status postgresql
   
   # Test database connection
   psql -U ifrs17_user -h localhost -d ifrs17_project
   ```

5. **Static Files Not Loading**
   ```bash
   # Recollect static files
   cd /var/www/ifrs17_multitenant
   source venv/bin/activate
   python manage.py collectstatic --noinput
   ```

6. **Request Timeout Errors (504 Gateway Timeout)**
   
   If you encounter timeout errors for long-running requests:
   
   ```bash
   # Step 1: Update Gunicorn timeout in config file
   sudo nano /etc/ifrs17_multitenant/gunicorn.conf.py
   # Change: timeout = 2400  # Adjust to your needs (in seconds)
   
   # Step 2: Update Supervisor command to include timeout
   sudo nano /etc/supervisor/conf.d/ifrs17_multitenant.conf
   # Add --timeout=2400 to the command line
   
   # Step 3: Update Nginx proxy timeouts (must be >= Gunicorn timeout)
   sudo nano /etc/nginx/sites-available/ifrs17
   # Update proxy_connect_timeout, proxy_send_timeout, proxy_read_timeout
   # Example: proxy_read_timeout 2400s;  # 40 minutes
   
   # Step 4: Test and reload configurations
   sudo nginx -t
   sudo systemctl reload nginx
   sudo supervisorctl reread
   sudo supervisorctl update
   sudo supervisorctl restart ifrs17_multitenant
   ```

6. **SSL Certificate Expired or Invalid Date Error**

   If you see browser errors like:
   ```
   Your connection is not private
   net::ERR_CERT_DATE_INVALID
   ```

   **Immediate Fix:**

   ```bash
   # Step 1: Check certificate expiration
   sudo certbot certificates

   # Step 2: Check certificate expiration date
   sudo openssl x509 -in /etc/letsencrypt/live/ifrs17.capessozim.com-0001/cert.pem -noout -dates

   # Step 3: If certificate is expired, renew it immediately
   # For wildcard certificates (requires DNS challenge):
   sudo certbot renew --cert-name ifrs17.capessozim.com-0001 --force-renewal

   # If DNS challenge is needed and configured:
   # The renewal should work automatically if DNS plugin is set up correctly
   
   # Step 4: If renewal fails, renew manually with DNS challenge
   sudo certbot certonly --manual --preferred-challenges dns \
     -d ifrs17.capessozim.com -d *.ifrs17.capessozim.com

   # Step 5: After renewal, reload nginx
   sudo systemctl reload nginx

   # Step 6: Verify certificate is updated
   sudo openssl x509 -in /etc/letsencrypt/live/ifrs17.capessozim.com-0001/cert.pem -noout -dates
   ```

   **If Certificate Renewal Keeps Failing:**

   ```bash
   # Option 1: Temporarily use HTTP only (not recommended for production)
   # Edit nginx config to remove SSL temporarily
   sudo nano /etc/nginx/sites-available/ifrs17
   # Comment out SSL server block, use HTTP only
   sudo nginx -t
   sudo systemctl reload nginx

   # Option 2: Get new certificate with correct DNS configuration
   # Delete old certificate
   sudo certbot delete --cert-name ifrs17.capessozim.com-0001

   # Re-obtain with proper DNS plugin configuration
   sudo certbot certonly \
     --dns-cloudflare \
     --dns-cloudflare-credentials /etc/letsencrypt/cloudflare.ini \
     --dns-cloudflare-zone capessozim.com \
     -d ifrs17.capessozim.com \
     -d *.ifrs17.capessozim.com \
     --preferred-challenges dns

   # Restore SSL configuration in nginx
   sudo nano /etc/nginx/sites-available/ifrs17
   # Uncomment SSL server block
   sudo nginx -t
   sudo systemctl reload nginx
   ```

   **Prevent Future Expiration:**

   ```bash
   # Ensure auto-renewal is working
   sudo certbot renew --dry-run

   # If dry-run fails, fix the renewal configuration first
   # Then set up proper cron job for automatic renewal
   sudo crontab -e
   # Add: 0 12 * * * /usr/bin/certbot renew --quiet && systemctl reload nginx
   ```

## Security Checklist

- [ ] Firewall configured (UFW)
- [ ] SSH key-based authentication
- [ ] Regular security updates
- [ ] SSL certificate installed
- [ ] Database user with limited privileges
- [ ] Application running as non-root user
- [ ] Log monitoring in place
- [ ] Regular backups configured
- [ ] Environment variables secured
- [ ] ifrs17-specific security measures for financial data

## Performance Optimization

1. **Database Optimization**
   - Configure PostgreSQL for production
   - Set up connection pooling
   - Regular VACUUM and ANALYZE
   - Optimize queries for liquidity calculations

2. **Caching**
   - Redis for session storage
   - Database query caching
   - Static file caching
   - Cache liquidity metrics for faster reporting

3. **Monitoring**
   - Set up application monitoring (e.g., Sentry)
   - Server monitoring (e.g., Prometheus + Grafana)
   - Log aggregation (e.g., ELK stack)
   - ifrs17-specific monitoring for risk thresholds

## ifrs17-Specific Considerations

1. **Data Security**
   - Encrypt sensitive financial data
   - Implement audit trails for all transactions
   - Regular security assessments

2. **Compliance**
   - Ensure regulatory compliance (Basel III, etc.)
   - Implement data retention policies
   - Regular compliance reporting

3. **High Availability**
   - Set up database replication
   - Implement load balancing
   - Plan for disaster recovery

This deployment guide provides a production-ready setup for your ifrs17 Project application with automated deployment, monitoring, and maintenance procedures specifically tailored for liquidity risk management requirements.