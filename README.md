# Discord Recipe Bot

A simple Discord bot that fetches random recipes based on a keyword (e.g., `!recipe ham`). It uses [TheMealDB](https://www.themealdb.com) by default and automatically falls back to [DummyJSON recipes](https://dummyjson.com/recipes) if TheMealDB cannot satisfy the request.

## Prerequisites

- Python 3.10+
- Discord bot token with `MESSAGE CONTENT INTENT` enabled (not required for slash commands but useful for prefix commands)

## Setup

1. Install dependencies:

   ```bash
   python -m venv .venv
   source .venv/bin/activate
   pip install -r requirements.txt
   ```

2. Export your bot token:

   ```bash
   export DISCORD_TOKEN="your_discord_bot_token"
   ```

3. Run the bot:

   ```bash
   python bot.py
   ```

## Usage

Invite your bot to a server and type:

```
!recipe ham
```

The bot will respond with an embed containing a random meal that includes your keyword, along with instructions and ingredients. Replace `ham` with any ingredient to get different recipes.
