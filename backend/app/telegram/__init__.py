"""Telegram bot module: authenticated bindings between chat + workspace user.

Design (M10):
 1. The user requests a one-time linking code from the web app
    (POST /auth/telegram/link-code). Codes expire in 15 minutes.
 2. In Telegram the user sends `/start <code>`; the bot verifies the code,
    binds the chat to the user, and stores the binding.
 3. The bot only ever acts with the bound user's own context. It never
    sends content to a chat without an authenticated binding, never asks
    callers for credentials, and never answers commands that would leak
    data across orgs (every query resolves through the binding).
 4. Outgoing bot replies also pass through reply-QC used in the app
    (no secret disclosure, no fabricated facts: status text is rendered
    from real API data only).
"""
