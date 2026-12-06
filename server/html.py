"""HTML pages for accounts. The public dashboard stays in site/."""

from __future__ import annotations

import html


def escape(value: object) -> str:
    return html.escape(str(value if value is not None else ""), quote=True)


def layout(title: str, body: str, page: str, extra_script: str = "") -> str:
    return f"""<!DOCTYPE html>
<html lang="en">
<head>
  <meta charset="utf-8">
  <meta name="viewport" content="width=device-width, initial-scale=1">
  <title>{escape(title)}</title>
  <link rel="stylesheet" href="/style.css?v=22">
</head>
<body data-page="{escape(page)}">
  <a class="skip" href="#main">Skip to content</a>
  <header class="top">
    <div class="wrap board-bar">
      <div class="board-sign">
        <div class="board-id">
          <p class="board-code" id="board-code"></p>
          <p class="board-city"><a href="/">FareWatch</a></p>
        </div>
        <h1 id="title">{escape(title)}</h1>
      </div>
      <p class="board-clock">
        <span id="clock-time">--:--</span>
        <span class="clock-zone">ET</span>
        <span class="visually-hidden">Eastern Time</span>
      </p>
      <div id="origin-picker" class="origin-picker"></div>
      <div class="top-actions account-nav" id="account-nav"></div>
    </div>
  </header>
  <main class="wrap" id="main">
    {body}
  </main>
  <script src="/clock.js?v=1"></script>
  <script src="/account.js?v=5"></script>
  {extra_script}
</body>
</html>
"""


def login_page() -> str:
    body = """
    <section class="auth-card">
      <p class="note">Accounts are invite-only. There is no public sign-up.</p>
      <form id="auth-form">
        <label>Email <input name="email" type="email" autocomplete="username" required></label>
        <label>Password <input name="password" type="password" autocomplete="current-password" required></label>
        <p id="form-error" class="form-error"></p>
        <button class="primary" type="submit">Sign in</button>
      </form>
      <p class="note"><a href="/account/forgot">Forgot password</a> · <a href="/request">Request access</a></p>
    </section>
    """
    return layout("Sign in", body, "login")


def request_page() -> str:
    body = """
    <section class="auth-card" id="request-card">
      <p class="note">Ask for an account. The request is emailed to the owner, who approves or denies it.</p>
      <form id="auth-form">
        <label>Name <input name="name" autocomplete="name" required></label>
        <label>Email <input name="email" type="email" autocomplete="email" required></label>
        <label>Note <textarea name="note" maxlength="2000" placeholder="Optional"></textarea></label>
        <p id="form-error" class="form-error"></p>
        <p id="form-note" class="note"></p>
        <button class="primary" type="submit">Request access</button>
      </form>
      <p class="note"><a href="/login">Already have an account?</a></p>
    </section>
    """
    return layout("Request access", body, "request")


def forgot_page() -> str:
    body = """
    <section class="auth-card">
      <form id="auth-form">
        <label>Email <input name="email" type="email" autocomplete="email" required></label>
        <p id="form-error" class="form-error"></p>
        <p id="form-note" class="note"></p>
        <button class="primary" type="submit">Email me a reset link</button>
      </form>
    </section>
    """
    return layout("Forgot password", body, "forgot")


def setup_page() -> str:
    body = """
    <section class="auth-card">
      <p class="note">Choose a password of at least 10 characters. This link works once.</p>
      <form id="auth-form">
        <label>Password <input name="password" type="password" autocomplete="new-password" required></label>
        <label>Confirm <input name="confirm" type="password" autocomplete="new-password" required></label>
        <p id="form-error" class="form-error"></p>
        <button class="primary" type="submit">Create account</button>
      </form>
    </section>
    """
    return layout("Set up your account", body, "setup")


def reset_page() -> str:
    body = """
    <section class="auth-card">
      <p class="note">Choose a new password of at least 10 characters. This link works once.</p>
      <form id="auth-form">
        <label>New password <input name="password" type="password" autocomplete="new-password" required></label>
        <label>Confirm <input name="confirm" type="password" autocomplete="new-password" required></label>
        <p id="form-error" class="form-error"></p>
        <button class="primary" type="submit">Save password</button>
      </form>
    </section>
    """
    return layout("Reset password", body, "reset")


def me_page() -> str:
    body = """
    <p id="coverage" class="note" aria-live="polite"></p>
    <p id="action-msg" class="note" aria-live="polite"></p>
    <div id="routes"></div>
    <section class="auth-card" id="watch-form-card">
      <h2>Edit watch</h2>
      <p class="note">One origin airport and up to five destinations. Each departure window is at most 31 days. Dates the main scrape already covers are reused. Anything outside that is scheduled on its own, and identical requests are fetched once. The board above lists the origin saved here.</p>
      <form id="watch-form">
        <label>Origin airport <input name="origin" maxlength="3" autocapitalize="characters" placeholder="BOS" required></label>
        <div id="destinations"></div>
        <p><button type="button" class="secondary" id="add-dest">Add destination</button></p>
        <p id="form-error" class="form-error"></p>
        <button class="primary" type="submit">Save routes</button>
      </form>
    </section>
    """
    return layout(
        "My routes",
        body,
        "me",
        '<script src="/board.js?v=2"></script>\n<script src="/me.js?v=3"></script>',
    )


def admin_home() -> str:
    body = """
    <section class="auth-card">
      <p><a href="/admin/requests">Access requests</a></p>
      <p><a href="/admin/queue">Scrape queue</a></p>
    </section>
    """
    return layout("Admin", body, "admin")


def admin_requests_page() -> str:
    body = """
    <section class="auth-card">
      <p class="note">Approve sends a one-time setup link. Deny closes the request. You can resend the setup email if someone did not receive it.</p>
      <div id="request-list"></div>
    </section>
    """
    return layout("Access requests", body, "admin-requests")


def admin_queue_page() -> str:
    body = """
    <p class="note">This queue is only available to the owner account.</p>
    <section id="queue" aria-label="Scrape queue"></section>
    """
    return layout("Scrape queue", body, "queue", '<script src="/queue.js?v=1"></script>')


def decide_page(name: str, email: str, note: str, token: str, action: str) -> str:
    preferred = "deny" if action == "deny" else "approve"
    body = f"""
    <section class="auth-card" data-token="{escape(token)}" data-action="{escape(preferred)}">
      <p><strong>{escape(name)}</strong> · {escape(email)}</p>
      <p class="note">{escape(note).replace(chr(10), "<br>")}</p>
      <p id="form-error" class="form-error"></p>
      <p id="form-note" class="note"></p>
      <div class="row-actions">
        <button type="button" class="primary" id="approve">Approve</button>
        <button type="button" class="secondary" id="deny">Deny</button>
      </div>
    </section>
    """
    return layout("Review request", body, "decide")


def invalid_link(message: str) -> str:
    body = f'<section class="auth-card"><p>{escape(message)}</p></section>'
    return layout("Link expired", body, "invalid")


def forbidden_page() -> str:
    body = """
    <section class="auth-card">
      <p>This page is only for the owner account.</p>
      <p class="note"><a href="/">Back to the dashboard</a></p>
    </section>
    """
    return layout("Not available", body, "forbidden")
