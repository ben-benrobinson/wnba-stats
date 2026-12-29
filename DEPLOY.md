# EC2 Deployment

## Instance setup

1. Launch an **EC2 t3.micro** running **Ubuntu** (the live server logs in as `ubuntu`), open port 80 (HTTP) and 22 (SSH) in the security group.

2. SSH in (`ssh -i ~/.ssh/wnba-pair.pem ubuntu@hoopmodel.io`) and install dependencies:

```bash
sudo apt install -y git python3.11 python3.11-venv nginx
```

3. Clone the repo:

```bash
cd /home/ubuntu
git clone https://github.com/ben-benrobinson/wnba-stats.git
cd wnba-stats
python3.11 -m venv venv
source venv/bin/activate
pip install -r requirements.txt
```

4. Seed initial data:

```bash
python -m scripts.bootstrap
```

## Running with Gunicorn

```bash
# Test it works
gunicorn -b 0.0.0.0:8050 dashboard.app:server

# Run as a background service
sudo tee /etc/systemd/system/wnba.service > /dev/null <<EOF
[Unit]
Description=WNBA Stats Dashboard
After=network.target

[Service]
User=ubuntu
WorkingDirectory=/home/ubuntu/wnba-stats
ExecStart=/home/ubuntu/wnba-stats/venv/bin/gunicorn -b 127.0.0.1:8050 -w 2 dashboard.app:server
Restart=always

[Install]
WantedBy=multi-user.target
EOF

sudo systemctl enable wnba
sudo systemctl start wnba
```

## Nginx reverse proxy (port 80 → 8050)

```bash
sudo tee /etc/nginx/conf.d/wnba.conf > /dev/null <<EOF
server {
    listen 80;
    server_name _;
    location / {
        proxy_pass http://127.0.0.1:8050;
        proxy_set_header Host \$host;
        proxy_set_header X-Real-IP \$remote_addr;
    }
}
EOF

sudo systemctl enable nginx
sudo systemctl restart nginx
```

## Nightly cron job (07:00 UTC)

The server's clock is on UTC, so this runs at 2am Eastern in winter and 3am in summer.

```bash
crontab -e
# Add this line:
0 7 * * * cd /home/ubuntu/wnba-stats && /home/ubuntu/wnba-stats/venv/bin/python -m scripts.nightly >> /home/ubuntu/wnba-nightly.log 2>&1
```

## Updating the app

```bash
cd /home/ubuntu/wnba-stats
git pull
sudo systemctl restart wnba
```

## Blog posts

Each post is one HTML file in `posts/`; the format is at the top of `dashboard/blog.py`.
A post goes live once it has a `published: YYYY-MM-DD` line and is deployed. `/blog`
and the links to it appear with the first published post.

This repository is public, so keep unapproved drafts out of commits. To preview
drafts locally:

```bash
BLOG_SHOW_DRAFTS=1 gunicorn -b 127.0.0.1:8050 dashboard.app:server   # then open /blog
```

## Google AdSense (banner ad)

Ads stay off until these environment variables are set, so deploying this code
changes nothing on its own besides the intro text, `/about`, `/methodology` and `/privacy`.

1. Sign up at https://adsense.google.com with `hoopmodel.io` as the site. Your
   publisher ID looks like `ca-pub-1234567890123456`.
2. Add the publisher ID to the service and restart. This loads the AdSense script
   (which Google uses to verify the site) and serves `/ads.txt`:

   ```bash
   sudo systemctl edit wnba
   # add:
   [Service]
   Environment=ADSENSE_CLIENT=ca-pub-1234567890123456

   sudo systemctl restart wnba
   curl -s localhost/ads.txt   # → google.com, pub-…, DIRECT, f08c47fec0942fa0
   ```

3. In AdSense, click **Request review** and wait for approval (days to a few weeks).
4. In AdSense > **Privacy & messaging**, publish a **European regulations** message
   (Google's free consent banner). Turn on its revocation option; the footer's
   "Privacy and cookie settings" link reopens it.
5. Once approved, create a **Display ad** unit (Ads > By ad unit), copy its
   `data-ad-slot` number, add it next to the client ID, and restart:

   ```
   Environment=ADSENSE_SLOT=1234567890
   ```

   The banner then appears under the navbar on every page.
