# AuthSpace deployment
Replace app.py, requirements.txt and Dockerfile together in Authproject- after preparing the services. The running demo uses a Render Docker Command override. Clear python /etc/secrets/demo.py so the new Dockerfile starts the application. Do this only when ready to switch databases. Existing temporary SQLite users are not migrated and will need to register again.

Use an empty dedicated Neon database. Configure Render environment variables privately before deploying.
- APP_ENV=production
- DATABASE_URL from Neon (direct PostgreSQL connection with TLS)
- BASE_URL=https://authspace-23211a05b3.onrender.com
- RESEND_API_KEY with sending access
- EMAIL_FROM using a sender on a verified Resend domain

Use /health as the health check. Test signup, restart, sign in again, request a reset and verify inbox delivery. Reset links expire after 30 minutes. Keep tokens out of proxy logs. The free Render service can still sleep.

Local tests require Python 3.12, pip install -r requirements.txt and pip install httpx. Run python test_flow.py for temporary SQLite or install pgserver and run python test_flow.py --postgres on a compatible host. Tests mock Resend.
For the Resend test sender, set RESET_TEST_EMAIL to the Resend account email and EMAIL_FROM to onboarding@resend.dev. Remove RESET_TEST_EMAIL only after switching to a verified sender.
