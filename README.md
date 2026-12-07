# Link Bot
1. Edit config.py and replace all example links and channel usernames. For private channels use numeric chat IDs and invite URLs.
2. Add banner.jpg next to bot.py (optional).
3. Add bot as administrator to both required channels.
4. Upload files to GitHub, create Railway project from repository.
5. Set BOT_TOKEN and ADMIN_ID in Railway Variables.
6. Attach persistent Volume at /data; set DB_PATH=/data/bot.db. Use one replica.
7. Deploy. Open /start; administrator opens /admin.
Polling is used, no public domain required. Captcha state is in RAM and resets on restart; users and statistics persist on the volume. Links already received cannot be revoked by the bot. Broadcasts target users who started the bot; blocked users count as failures.
