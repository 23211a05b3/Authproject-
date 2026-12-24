# AuthSpace
FastAPI + SQLite authentication with responsive HTML forms.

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
Signup validates email and matching 12–128 character passwords; unique normalized emails are enforced by SQLite. Passwords use salted scrypt. Login compares hashes and issues a random 24-hour session cookie; only its SHA-256 digest is stored in SQLite. Dashboard checks the session on every request. Logout deletes the server session. Forgot password returns a generic response; a random 30-minute reset link is sent via SMTP STARTTLS. Reset consumes the token transactionally and revokes all existing sessions. Forms use CSRF tokens, parameterized SQL, HTML escaping, security headers, HttpOnly/SameSite cookies and Secure cookies in production. Database-backed IP throttling limits each action to 15 attempts per 15 minutes. Email ownership is not verified at signup. Signup errors and SMTP timing may reveal account existence; add email verification, account-based throttling and asynchronous mail before high-risk production use.

## GitHub
Create an empty repository on GitHub, then run:
```sh
git init
git add .
git commit -m "Initial authentication project"
git branch -M main
git remote add origin https://github.com/YOUR_USERNAME/authproject.git
git push -u origin main
```
## Deployment (Render or another Docker host)
Create a Docker web service from the repository. Attach a persistent disk at /data (may require a paid plan); SQLite must not use ephemeral storage. Set DATABASE_PATH=/data/auth.db, APP_ENV=production, BASE_URL=https://YOUR-SERVICE.onrender.com, SMTP_HOST, SMTP_PORT (587), SMTP_FROM, SMTP_USER and SMTP_PASSWORD as required by your mail provider. Use a provider/host combination allowing outbound SMTP. Set health check to /health. Use one instance, and configure trusted proxy IPs for Uvicorn if needed for accurate client throttling. Ensure the disk is writable by the container user. Deploy, then verify signup, login, logout, reset email delivery, and persistence after restart. Back up the database regularly. Never commit credentials. The actual public URL is supplied by the hosting dashboard after deployment.
