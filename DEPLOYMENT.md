# KARMIQ — Production Deployment Guide (Ubuntu EC2 + Gunicorn + Nginx)

> **Important:** Nothing in this guide has been executed automatically on AWS. Do not launch EC2 instances or purchase a domain until you review hosting costs and approve them yourself.

- **Repository:** `https://github.com/karthiktatipamula5-cmd/karmiq`
- **Settings modules:** `config.settings` (local dev) / `config.settings_prod` (production)
- **WSGI entry point:** `config.wsgi:application`

---

## SQLite vs. PostgreSQL Recommendation

- **Short-term / College Demo (low traffic, single EC2 instance):** SQLite works out of the box if you run regular backups and keep Gunicorn workers low (`2–3`).
- **Real Public Traffic / Multi-User Production (recommended):** Migrate to **PostgreSQL** (either installed on the same Ubuntu server or AWS RDS). SQLite allows only one writer at a time, which can cause `"database is locked"` errors under concurrent writes (quotations, messages, project updates).

### Safe SQLite → PostgreSQL Migration Plan (Do NOT delete `db.sqlite3` first!)

1. **Back up local SQLite first:** copy `db.sqlite3` to a safe backup folder.
2. **Export existing data (run locally while on SQLite):**
   ```bash
   python manage.py dumpdata --natural-foreign --natural-primary \
     -e contenttypes -e auth.Permission --indent 2 > karmiq_data_backup.json
   ```
   *(Never commit `karmiq_data_backup.json` to GitHub — it contains user data.)*
3. **Create a PostgreSQL database and user on Ubuntu (or RDS)**, install `psycopg[binary]==3.2.6` (uncomment in `requirements.txt`), and set `DJANGO_DB_*` variables in `.env`.
4. **Apply migrations to the empty PostgreSQL database:**
   ```bash
   python manage.py migrate
   ```
5. **Load your backup data:**
   ```bash
   python manage.py loaddata karmiq_data_backup.json
   ```
6. **Verify counts** (users, worker profiles, requests, quotations, projects, reviews, messages) before removing `karmiq_data_backup.json`. Keep `db.sqlite3` safely archived until you are 100% confident.

---

## Step 1: Prepare the AWS EC2 Ubuntu Server

In the AWS EC2 Console (manual step — do only when ready):
- **OS:** Ubuntu Server 24.04 LTS (64-bit x86).
- **Instance type:** `t3.micro` or `t2.micro` (1 vCPU, 1 GB RAM — sufficient for demo/low traffic; add a 2 GB swap file if needed).
- **Storage:** 20–30 GB gp3 EBS volume (leaves room for uploaded portfolio and project images).
- **Key pair:** Download your `.pem` key file and keep it private (never commit it to Git).
- **Security Group (Firewall):**
  - **SSH (`22/TCP`):** Restrict to **My IP** only (never `0.0.0.0/0`).
  - **HTTP (`80/TCP`):** Allow `0.0.0.0/0` (needed for redirects & Let's Encrypt).
  - **HTTPS (`443/TCP`):** Allow `0.0.0.0/0`.
  - **Do NOT open port `8000` or `8080`** publicly!

---

## Step 2: Connect to the Server via SSH *(run on your local PC)*

```powershell
ssh -i "C:\path\to\your-key.pem" ubuntu@YOUR_EC2_PUBLIC_IP
```

On Linux/macOS, run `chmod 400 your-key.pem` first if SSH warns about key permissions.

---

## Step 3: Install Python and System Packages *(run on EC2)*

```bash
sudo apt update && sudo apt upgrade -y
sudo apt install -y python3 python3-venv python3-pip nginx git ufw certbot python3-certbot-nginx \
    libjpeg-dev zlib1g-dev libwebp-dev
```

Enable the Ubuntu firewall safely (allow SSH first so you don't lock yourself out!):

```bash
sudo ufw allow OpenSSH
sudo ufw allow 'Nginx Full'
sudo ufw enable
sudo ufw status
```

---

## Step 4: Clone the KARMIQ GitHub Repository *(run on EC2)*

```bash
cd /home/ubuntu
git clone https://github.com/karthiktatipamula5-cmd/karmiq.git
cd /home/ubuntu/karmiq
```

---

## Step 5: Set Environment Variables *(run on EC2)*

Create `/home/ubuntu/karmiq/.env` from the template (never commit `.env`):

```bash
cp .env.example .env
nano .env
```

Generate a **brand-new** strong secret key first:

```bash
python3 -c "from django.core.management.utils import get_random_secret_key; print(get_random_secret_key())"
```

Set at minimum these values inside `.env`:

```env
DJANGO_SETTINGS_MODULE=config.settings_prod
DJANGO_DEBUG=False
DJANGO_SECRET_KEY=paste-your-new-generated-key-here
DJANGO_ALLOWED_HOSTS=your-domain.com,www.your-domain.com,YOUR_EC2_PUBLIC_IP
DJANGO_CSRF_TRUSTED_ORIGINS=https://your-domain.com,https://www.your-domain.com
DJANGO_HTTPS_ENABLED=True
```

*(If testing over plain HTTP before pointing a domain, temporarily set `DJANGO_HTTPS_ENABLED=False` and switch it back to `True` right after Step 12!)*

Lock down `.env` file permissions:

```bash
chmod 600 /home/ubuntu/karmiq/.env
```

---

## Step 6: Create Virtual Environment & Install Dependencies *(run on EC2)*

```bash
python3 -m venv venv
source venv/bin/activate
pip install --upgrade pip
pip install -r requirements.txt
```

---

## Step 7: Run Database Migrations & Create Admin *(run on EC2)*

```bash
set -a && source .env && set +a
python manage.py check --deploy
python manage.py migrate
python manage.py createsuperuser
```

---

## Step 8: Collect Static Files & Prepare Media Folder *(run on EC2)*

```bash
python manage.py collectstatic --noinput
mkdir -p /home/ubuntu/karmiq/media
sudo chown -R ubuntu:www-data /home/ubuntu/karmiq/media /home/ubuntu/karmiq/staticfiles
sudo chmod -R 775 /home/ubuntu/karmiq/media
```

*(To transfer existing local portfolio/project images from your PC, copy your local `media/` folder into `/home/ubuntu/karmiq/media/` using `scp -r -i your-key.pem media ubuntu@YOUR_EC2_IP:/home/ubuntu/karmiq/`.)*

---

## Step 9: Configure Gunicorn *(run on EC2)*

Test that Gunicorn loads Django cleanly (press `Ctrl+C` once it says `Listening`):

```bash
gunicorn --config deploy/gunicorn.conf.py --bind 127.0.0.1:8000 config.wsgi:application
```

---

## Step 10: Configure systemd Service & Socket *(run on EC2)*

```bash
sudo cp deploy/karmiq.socket /etc/systemd/system/karmiq.socket
sudo cp deploy/karmiq.service /etc/systemd/system/karmiq.service
sudo systemctl daemon-reload
sudo systemctl enable --now karmiq.socket
sudo systemctl enable --now karmiq.service
sudo systemctl status karmiq.socket karmiq.service
```

Check Gunicorn logs anytime with:

```bash
sudo journalctl -u karmiq.service -n 50 --no-pager
```

---

## Step 11: Configure Nginx *(run on EC2)*

```bash
sudo cp deploy/nginx.karmiq.conf /etc/nginx/sites-available/karmiq
sudo nano /etc/nginx/sites-available/karmiq   # replace your-domain.com
sudo ln -s /etc/nginx/sites-available/karmiq /etc/nginx/sites-enabled/karmiq
sudo rm -f /etc/nginx/sites-enabled/default
sudo nginx -t
sudo systemctl restart nginx
```

---

## Step 12: Configure HTTPS with Let's Encrypt *(run on EC2, requires a domain pointed to EC2 IP)*

1. Point your domain's `A` record (`@` and `www`) to your EC2 public IP.
2. Run Certbot:
   ```bash
   sudo certbot --nginx -d your-domain.com -d www.your-domain.com
   ```
3. Ensure `DJANGO_HTTPS_ENABLED=True` in `.env`, then restart Gunicorn:
   ```bash
   sudo systemctl restart karmiq.service
   ```
4. Certbot installs automatic renewal. Verify with:
   ```bash
   sudo certbot renew --dry-run
   ```

---

## Step 13: Test the Public Website

Open `https://your-domain.com` and verify:
- Homepage loads with CSS, Bootstrap icons, and no `404` static files.
- Register, log in (as customer, worker, and admin), and log out.
- Upload a worker profile picture & portfolio image and verify it loads from `/media/...`.
- Submit a service request, quotation, message, project update, and review.
- Confirm `/accounts/manage/` returns `403` for normal users and loads for your superuser.
- Confirm `http://YOUR_EC2_IP:8000` is unreachable from outside.
- **Note:** Browser speech recognition (`Web Speech API`) requires **HTTPS** in production—it works automatically once Step 12 is complete.

---

## Step 14: Updating KARMIQ After GitHub Changes *(run on EC2)*

```bash
cd /home/ubuntu/karmiq
source venv/bin/activate
set -a && source .env && set +a

git pull origin main
pip install -r requirements.txt
python manage.py migrate
python manage.py collectstatic --noinput
python manage.py check --deploy

sudo systemctl restart karmiq.service
sudo systemctl reload nginx
```

---

## Backups & Recovery Guidance

- **SQLite backup (daily cron example):**
  ```bash
  sqlite3 /home/ubuntu/karmiq/db.sqlite3 ".backup '/home/ubuntu/backups/karmiq_$(date +%F).sqlite3'"
  ```
- **PostgreSQL backup (daily cron example):**
  ```bash
  pg_dump -U karmiq_user karmiq_db | gzip > /home/ubuntu/backups/karmiq_$(date +%F).sql.gz
  ```
- **Media backup:** Back up `/home/ubuntu/karmiq/media/` regularly (`tar -czf` or sync to AWS S3) so worker portfolio and project progress photos are never lost.
- **Recovery test:** Periodically restore a backup into a temporary database and verify row counts.
