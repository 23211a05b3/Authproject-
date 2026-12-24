# AuthSpace
FastAPI authentication with PostgreSQL in production and SQLite locally with responsive HTML forms.

## Local setup
Python 3.12 recommended. In the project directory:
```sh
python -m venv .venv
# Windows: .venv\Scripts\activate
# macOS/Linux: source .venv/bin/activate
pip install -r requirements.txt
uvicorn app:app --reload
```
Open http://localhost:8000. Local reset links appear in the server terminal unless SMTP is configured.

## Auth flow and security
Signup validates email and matching 12–128 character passwords; unique normalized emails are enforced by the database. Passwords use salted scrypt. Login compares hashes and issues a random 24-hour session cookie; only its SHA-256 digest is stored in SQLite. Dashboard checks the session on every request. Logout deletes the server session. Forgot password returns a generic response; a random 30-minute reset link is sent via Resend in production or SMTP locally. Reset consumes the token transactionally and revokes all existing sessions. Forms use CSRF tokens, parameterized SQL, HTML escaping, security headers, HttpOnly/SameSite cookies and Secure cookies in production. Database-backed IP throttling limits each action to 15 attempts per 15 minutes. Email ownership is not verified at signup. Signup errors and email delivery timing may reveal account existence; add email verification, account-based throttling and asynchronous mail before high-risk production use.

## Hosted deployment

[Open AuthSpace](https://authspace-23211a05b3.onrender.com)

The hosted app uses a small PostgreSQL connection pool and Resend over HTTPS. Password reset emails are currently limited to the configured test recipient. Other users can sign up, sign in, and sign out. Use test credentials. The free web service can take time to start after inactivity.

See [deployment and test instructions](DEPLOY.md). The Dockerfile runs the app directly. Leave the Docker Command override blank on Render.
