# Instagram, YouTube & X Video Downloader — Telegram Bot

**English** | [فارسی](#فارسی)

A Telegram bot that automatically downloads media from links posted in a group
(or sent to it directly) and replies with the video or photo right in the chat.

## Features

- Automatic link detection in group messages
- Supported platforms:
  - **YouTube** (`youtube.com`, `youtu.be`) — videos and Shorts
  - **Instagram** (`instagram.com`) — reels, video posts, photo posts,
    carousels (sent as an album) and stories
  - **X / Twitter** (`x.com`, `twitter.com`) — videos and photos
  - **TikTok** (`tiktok.com`, `vt.tiktok.com`, `vm.tiktok.com`) — videos and photo posts
- Downloads with `yt-dlp`, merges/converts with `ffmpeg`, photos and
  carousels with `gallery-dl`
- All bot messages are in English
- Quality is capped (default 720p, 480p on Railway) and automatically
  lowered (360p, then 240p) when a video is too large
- Respects Telegram's 50 MB bot upload limit and explains clearly when a
  file is still too large even at the lowest quality
- Per-user cooldown and a limit on simultaneous downloads
- Temporary files are deleted after sending
- Runs with Docker or directly with Python

## Setup

### 1. Create the bot in BotFather

1. Message `@BotFather` on Telegram and send `/newbot`.
2. Pick a name and username, for example:
   - Name: `Instagram, YouTube & X Video Downloader`
   - Username: `@InstaYTXDownloaderBot`
3. Copy the bot token. Never share it or commit it to GitHub.
4. Send `/setprivacy`, choose the bot and select **Disable**.
   This is required, otherwise the bot cannot see links posted in groups.
5. Optionally set a profile picture with `/setuserpic` and a description
   with `/setdescription`.
6. Add the bot to your group. With privacy mode disabled it does not need
   to be an admin.

### 2. Run with Docker

```bash
cp .env.example .env
# put BOT_TOKEN in .env
docker compose up -d --build
docker compose logs -f
```

### 3. Run without Docker

Requires Python 3.11+ and `ffmpeg`.

```bash
python -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
export BOT_TOKEN=<your bot token>
python bot.py
```

## Free deployment on Railway

The Railway free plan includes $5/month of usage credit and does not require
a card. Free services sleep after a few minutes without outbound traffic, but
a polling Telegram bot keeps an outbound connection to Telegram and usually
stays awake. Limits: 0.5 GB RAM, and credit is consumed by RAM, CPU and
egress traffic. Downloading and re-uploading videos uses a lot of traffic, so
the credit may run out before the end of the month.

1. Push this project to GitHub **without** `.env` or any token.
2. In Railway, create a **New Project → Deploy from GitHub repo** and pick
   this repository. The `Dockerfile` is used automatically.
3. Open the service card and go to **Variables**. Add each variable
   separately with **New Variable** (or use **Raw Editor** for these four
   simple lines):

   ```text
   BOT_TOKEN=<your bot token>
   MAX_HEIGHT=480
   MAX_CONCURRENT=1
   COOLDOWN_SECONDS=30
   ```

4. Deploy and check **Deployments → View Logs** for `Bot started`.
5. Add the bot to a group and test a link.

Updating the code later is enough: push to GitHub and Railway redeploys
automatically. To point the same server at a different bot, just change the
`BOT_TOKEN` variable and redeploy.

Before signing up, check Railway's terms and availability in your country.
Do not use false information to bypass restrictions.

## Instagram photos and stories (cookies)

Instagram blocks photo and story downloads from servers without a logged-in
account. Public reels often work without cookies, but photo posts, carousels
and stories usually need them.

1. Log in to Instagram in a desktop browser with a **secondary account**
   (not your main one).
2. Export cookies with the "Get cookies.txt LOCALLY" browser extension.
3. In Railway **Variables**, click **New Variable** (do not use Raw Editor,
   the cookie text is multi-line):
   - Name: `INSTAGRAM_COOKIES`
   - Value: the full contents of the exported cookies file
4. Save and redeploy if Railway asks.

The cookie file should start with `# Netscape HTTP Cookie File` and contain
`sessionid`, `ds_user_id` and `csrftoken`. Treat it like a password: never
commit it to GitHub and never send it to anyone.

Alternatively, for local runs, save the file and set `COOKIES_FILE` to its path.

## Configuration

| Variable | Default | Description |
| --- | --- | --- |
| `BOT_TOKEN` | — | BotFather token (required) |
| `MAX_HEIGHT` | `720` | Maximum video height; use `480` on Railway |
| `MAX_VIDEO_BYTES` | `50331648` | Maximum file size to send (48 MiB) |
| `MAX_CONCURRENT` | `2` | Simultaneous downloads; use `1` on Railway |
| `COOLDOWN_SECONDS` | `20` | Minimum seconds between requests per user |
| `INSTAGRAM_COOKIES` | empty | Contents of a Netscape cookies.txt export |
| `COOKIES_FILE` | empty | Path to a cookies file (local runs) |

## Notes

- Only download public content that you own or have the right to share.
- Private, paid or DRM-protected content is not supported.
- YouTube and Instagram may temporarily block downloads from server IPs;
  cookies from your own account usually help.
- Videos that stay above 50 MB even at 240p cannot be sent by a Telegram
  bot; the bot replies with a clear message in that case.
- For heavy public use, consider an allowlist of groups and bandwidth
  monitoring.

## Tests

```bash
python -m unittest -v
```

---

# فارسی

## ربات تلگرام دانلود ویدیو از اینستاگرام، یوتیوب و X

ربات تلگرامی که لینک‌های فرستاده‌شده در گروه (یا چت خصوصی) را خودکار تشخیص
می‌دهد، ویدیو یا عکس را دانلود می‌کند و همان‌جا در چت می‌فرستد.

## قابلیت‌ها

- تشخیص خودکار لینک در پیام‌های گروه
- پلتفرم‌های پشتیبانی‌شده:
  - **یوتیوب** (`youtube.com` و `youtu.be`) — ویدیو و Shorts
  - **اینستاگرام** (`instagram.com`) — ریلز، پست ویدیویی، پست عکس،
    کاروسل (به‌صورت آلبوم) و استوری
  - **ایکس / توییتر** (`x.com` و `twitter.com`) — ویدیو و عکس
  - **تیک‌تاک** (`tiktok.com` و لینک‌های کوتاه `vt.tiktok.com` و
    `vm.tiktok.com`) — ویدیو و پست عکس
- دانلود ویدیو با `yt-dlp`، ادغام و تبدیل با `ffmpeg` و دانلود عکس و
  کاروسل با `gallery-dl`
- همه پیام‌های ربات به زبان انگلیسی است
- سقف کیفیت ویدیو (پیش‌فرض 720p و روی Railway برابر 480p) و پایین‌آوردن
  خودکار کیفیت (360p و بعد 240p) وقتی ویدیو حجیم است
- رعایت سقف ارسال ۵۰ مگابایتی ربات‌های تلگرام و پیام واضح وقتی فایل حتی
  با پایین‌ترین کیفیت هم بزرگ‌تر از سقف است
- محدودیت زمانی برای هر کاربر و سقف دانلود هم‌زمان
- حذف خودکار فایل‌های موقت بعد از ارسال
- اجرا با Docker یا مستقیم با پایتون

## راه‌اندازی

### ۱. ساخت ربات در BotFather

۱. در تلگرام به `@BotFather` پیام بده و `/newbot` را بزن.
۲. اسم و آیدی انتخاب کن، مثلاً:
   - اسم: `Instagram, YouTube & X Video Downloader`
   - آیدی: `@InstaYTXDownloaderBot`
۳. توکن ربات را کپی کن. هرگز آن را به اشتراک نگذار یا در GitHub آپلود نکن.
۴. دستور `/setprivacy` را بزن، ربات را انتخاب کن و **Disable** را بزن.
   این قدم لازم است؛ وگرنه ربات لینک‌های داخل گروه را نمی‌بیند.
۵. در صورت تمایل با `/setuserpic` عکس پروفایل و با `/setdescription`
   توضیحات ربات را بگذار:
   > Send an Instagram, YouTube or X link and get the video right here in
   > Telegram. Works automatically in groups too.
۶. ربات را به گروه اضافه کن. با خاموش بودن Privacy Mode نیازی به ادمین
   بودن ندارد.

### ۲. اجرا با Docker

```bash
cp .env.example .env
# توکن ربات را داخل .env بگذار
docker compose up -d --build
docker compose logs -f
```

### ۳. اجرا بدون Docker

پیش‌نیاز: Python 3.11+ و `ffmpeg`

```bash
python -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
export BOT_TOKEN=<توکن ربات>
python bot.py
```

## دیپلوی رایگان روی Railway

پلن رایگان Railway ماهانه ۵ دلار اعتبار مصرف می‌دهد و کارت نمی‌خواهد.
سرویس‌های رایگان بعد از چند دقیقه بی‌ترافیکی می‌خوابند، اما ربات Polling
چون اتصال خروجی به تلگرام را نگه می‌دارد معمولاً بیدار می‌ماند.
محدودیت‌ها: حداکثر 0.5GB رم و مصرف اعتبار بر اساس رم، پردازنده و ترافیک
خروجی؛ دانلود و ارسال ویدیو ترافیک زیادی مصرف می‌کند و ممکن است اعتبار
قبل از پایان ماه تمام شود.

۱. پروژه را بدون فایل `.env` و توکن روی GitHub بگذار.
۲. در Railway گزینه **New Project → Deploy from GitHub repo** را بزن و این
   ریپو را انتخاب کن. `Dockerfile` به‌صورت خودکار استفاده می‌شود.
۳. روی کارت سرویس کلیک کن و به تب **Variables** برو. متغیرها را با
   **New Variable** یکی‌یکی اضافه کن (یا برای همین چهار خط ساده از
   **Raw Editor** استفاده کن):

   ```text
   BOT_TOKEN=<توکن ربات>
   MAX_HEIGHT=480
   MAX_CONCURRENT=1
   COOLDOWN_SECONDS=30
   ```

۴. دیپلوی کن و در **Deployments → View Logs** دنبال `Bot started` بگرد.
۵. ربات را به گروه اضافه کن و یک لینک تست بفرست.

برای به‌روزرسانی کد کافی است تغییرات را روی GitHub بفرستی؛ Railway خودکار
دوباره دیپلوی می‌کند. برای وصل‌کردن همین سرور به یک ربات دیگر هم فقط مقدار
متغیر `BOT_TOKEN` را عوض کن و دوباره دیپلوی بزن.

قبل از ثبت‌نام، شرایط استفاده و امکان استفاده از کشور محل اقامتت را در
سایت سرویس بررسی کن و اطلاعات نادرست وارد نکن.

## عکس و استوری اینستاگرام (کوکی)

اینستاگرام دانلود عکس و استوری از سرور بدون ورود به حساب را مسدود می‌کند.
ریلز عمومی معمولاً بدون کوکی کار می‌کند، اما پست عکس، کاروسل و استوری
معمولاً به کوکی نیاز دارند.

۱. با یک **حساب فرعی** (نه حساب اصلی) در مرورگر کامپیوتر وارد اینستاگرام شو.
۲. با افزونه «Get cookies.txt LOCALLY» فایل کوکی را خروجی بگیر.
۳. در Railway، بخش **Variables**، دکمه **New Variable** را بزن (از
   Raw Editor استفاده نکن، چون متن کوکی چندخطی است):
   - اسم: `INSTAGRAM_COOKIES`
   - مقدار: کل متن فایل کوکی خروجی‌گرفته‌شده
۴. ذخیره کن و اگر Railway خواست، دوباره دیپلوی بزن.

فایل کوکی باید با `# Netscape HTTP Cookie File` شروع شود و شامل
`sessionid` و `ds_user_id` و `csrftoken` باشد. مثل رمز عبور با آن رفتار
کن: هرگز در GitHub آپلودش نکن و برای کسی نفرست.

برای اجرای محلی هم می‌توانی فایل را ذخیره کنی و مسیرش را در `COOKIES_FILE`
بگذاری.

## تنظیمات

| متغیر | پیش‌فرض | توضیح |
| --- | --- | --- |
| `BOT_TOKEN` | — | توکن BotFather (لازم) |
| `MAX_HEIGHT` | `720` | حداکثر ارتفاع ویدیو؛ روی Railway برابر `480` |
| `MAX_VIDEO_BYTES` | `50331648` | حداکثر حجم فایل ارسالی (۴۸ مگابایت) |
| `MAX_CONCURRENT` | `2` | دانلود هم‌زمان؛ روی Railway برابر `1` |
| `COOLDOWN_SECONDS` | `20` | فاصله مجاز بین درخواست‌های هر کاربر (ثانیه) |
| `INSTAGRAM_COOKIES` | خالی | متن فایل کوکی با فرمت Netscape |
| `COOKIES_FILE` | خالی | مسیر فایل کوکی (اجرای محلی) |

## نکته‌های مهم

- فقط محتوای عمومی و محتوایی را دانلود و منتشر کن که حق اشتراک‌گذاری آن
  را داری.
- محتوای خصوصی، پولی یا دارای DRM پشتیبانی نمی‌شود.
- یوتیوب و اینستاگرام گاهی دانلود از آی‌پی سرور را موقتاً محدود می‌کنند؛
  کوکی حساب خودت معمولاً کمک می‌کند.
- ویدیوهایی که حتی با کیفیت 240p بالای ۵۰ مگابایت بمانند با ربات تلگرام
  قابل ارسال نیستند و ربات در این حالت پیام واضح می‌دهد.
- برای استفاده عمومی و تعداد گروه زیاد، بهتر است لیست گروه‌های مجاز و
  مانیتورینگ مصرف پهنای باند اضافه شود.

## تست

```bash
python -m unittest -v
```
