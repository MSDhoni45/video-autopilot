# Video Autopilot — Setup Guide

Generates AI videos with Higgsfield → posts to Instagram (Reels) + LinkedIn (video posts) automatically.

---

## Architecture

```
Claude (topic + prompt + captions)
    ↓
Higgsfield API (video generation)
    ↓ Telegram approval (optional)
    ↓──────────────────────────────┐
Instagram Reel               LinkedIn Video Post
```

---

## Step 1: Install dependencies

```bash
cd ~/video-autopilot
pip install -r requirements.txt
```

---

## Step 2: Configure credentials

```bash
cp .env.example .env
```

Edit `.env` and fill in each section below.

---

## Step 3: Higgsfield API key

1. Go to **https://cloud.higgsfield.ai** and log in
2. Navigate to **API** or **Settings → API Keys**
3. Create a new API key and copy it
4. Paste it as `HIGGSFIELD_API_KEY` in `.env`

> **Note:** Verify the exact API endpoint by checking your Higgsfield dashboard docs.  
> The default endpoints used are:  
> - Text-to-video: `POST https://api.higgsfield.ai/v1/text2video`  
> - Image-to-video: `POST https://api.higgsfield.ai/v1/image2video`  
> If your dashboard shows different paths, update `BASE_URL` / `endpoint` in `higgsfield_client.py`.

---

## Step 4: Instagram Business Account + Meta App

Instagram's API only works with **Business or Creator accounts** connected to a **Facebook Page**.

### 4a. Convert your Instagram to a Business/Creator account
- Instagram app → Settings → Account → Switch to Professional Account

### 4b. Connect Instagram to a Facebook Page
- Facebook → Settings → Instagram → Connect Account

### 4c. Create a Meta Developer App
1. Go to **https://developers.facebook.com/apps**
2. Click **Create App** → Choose **Business** type
3. Add the **Instagram Graph API** product

### 4d. Get your Instagram Business Account ID
1. In your app dashboard → Instagram Graph API → **Getting Started**
2. Use the Graph API Explorer to call:
   ```
   GET /me/accounts → find your Page access token
   GET /{page-id}?fields=instagram_business_account → get IG account ID
   ```
3. Paste the ID as `INSTAGRAM_ACCOUNT_ID` in `.env`

### 4e. Generate a Long-Lived Access Token
1. In Graph API Explorer, select your app + page, add these permissions:
   - `instagram_basic`
   - `instagram_content_publish`
   - `pages_read_engagement`
2. Generate token → Exchange for long-lived token (60-day expiry):
   ```bash
   curl "https://graph.facebook.com/v20.0/oauth/access_token?grant_type=fb_exchange_token&client_id=APP_ID&client_secret=APP_SECRET&fb_exchange_token=SHORT_LIVED_TOKEN"
   ```
3. Paste the long-lived token as `INSTAGRAM_ACCESS_TOKEN` in `.env`

> **Token refresh:** Tokens expire after 60 days of inactivity. Re-run step 4e or implement auto-refresh.

---

## Step 5: LinkedIn API

### 5a. Create a LinkedIn Developer App
1. Go to **https://www.linkedin.com/developers/apps**
2. Create App → fill in name, page, logo
3. Go to **Auth** tab → copy **Client ID** and **Client Secret**
4. Add Redirect URL: `http://localhost:8080/callback`
5. Go to **Products** tab → Request access to:
   - **Share on LinkedIn**
   - **Sign In with LinkedIn using OpenID Connect**

### 5b. Authenticate
```bash
cd ~/video-autopilot
python linkedin_auth.py
```
This opens your browser, you log in, and `.env` is updated automatically.

> **Token refresh:** LinkedIn tokens expire after 60 days — re-run `linkedin_auth.py` monthly.

---

## Step 6: Telegram Bot (optional but recommended)

Telegram lets you approve/reject posts before they go live.

1. Message **@BotFather** on Telegram → `/newbot` → copy the bot token
2. Start a chat with your bot, then run:
   ```bash
   curl "https://api.telegram.org/bot{YOUR_TOKEN}/getUpdates"
   ```
   Find your `chat.id` in the response
3. Set `TELEGRAM_BOT_TOKEN` and `TELEGRAM_CHAT_ID` in `.env`

To disable Telegram approval: set `SKIP_TELEGRAM=true` in `.env`

---

## Step 7: Test everything

```bash
cd ~/video-autopilot

# Test Higgsfield generation only
python -c "from higgsfield_client import generate_video; print(generate_video('A cinematic aerial view of a futuristic city at golden hour'))"

# Test one full pipeline run (with Telegram approval)
python main.py --once

# Test with a specific topic
python main.py --topic "Why AI video will replace traditional ads in 2025"
```

---

## Step 8: Run the scheduler

```bash
# Foreground (Ctrl+C to stop)
python main.py

# Background (keep running 24/7)
nohup python main.py > autopilot.log 2>&1 &

# Or with screen
screen -S video-autopilot
python main.py
# Ctrl+A, D to detach
```

---

## Configuration reference

| `.env` key | Description |
|---|---|
| `POST_HOURS` | UTC hours to post (e.g. `3,11` = 8:30 AM + 4:30 PM IST) |
| `CONTENT_NICHE` | Your brand niche — informs Claude's topic/prompt generation |
| `SKIP_INSTAGRAM` | `true` to skip Instagram posting |
| `SKIP_LINKEDIN` | `true` to skip LinkedIn posting |
| `SKIP_TELEGRAM` | `true` to auto-approve without Telegram |

---

## Troubleshooting

| Error | Fix |
|---|---|
| `HIGGSFIELD_API_KEY not set` | Add key to `.env` |
| `Higgsfield generate error 401` | Check API key is correct |
| `Higgsfield generate error 404` | Wrong endpoint — check dashboard and update `higgsfield_client.py` |
| `INSTAGRAM_ACCESS_TOKEN not set` | Complete Step 4 |
| `Instagram create container error 400` | Token missing `instagram_content_publish` permission |
| `LINKEDIN_ACCESS_TOKEN not set` | Run `python linkedin_auth.py` |
| `LinkedIn 403` | Your LinkedIn app may need additional product approvals |
| Telegram timeout | Increase timeout in `telegram_notifier.py` or set `SKIP_TELEGRAM=true` |
