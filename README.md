# SMC centralised church fundraising
A mobile browser application with a shared SQLite database on one server. Three empty stalls are created automatically; no historical/sample sales are inserted. Catalogue is inherited from the earlier cake-sale prototype and should be checked by the administrator.

## Run locally
Python 3.11+; install `pip install -r requirements.txt`. Set `SMC_ADMIN_KEY` to a strong unique password and `SMC_SESSION_SECRET` to a random value of at least 32 characters (generate with `python -c "import secrets; print(secrets.token_hex(32))"`). Start `uvicorn app:app --host 0.0.0.0 --port 8000`. Open http://localhost:8000. Other devices on the same trusted network can use the host IP and port; use HTTPS for any real deployment.

## Publish
Deploy Dockerfile to a hosting provider supporting a persistent disk, e.g. a single paid web service with a disk mounted at `/data`. Set the two secrets above as private environment variables, and `SMC_DB=/data/smc.sqlite3`. Use a single service instance; do not put the SQLite file on ephemeral storage or share it between multiple replicas. Enable HTTPS and provider rate limiting on `/api/login`; restrict server access. The provider gives a public HTTPS URL to share. No hosting account or live URL is provisioned here. Back up the database regularly using SQLite's backup API. Rotate the session secret to revoke existing sessions; changing a stall key alone does not revoke existing tokens. Access keys should be long random passwords, not four-digit PINs. For long-term production use add expiring sessions, stronger password hashing, rate limiting and audit/void workflows.

## First use
1. Sign in as Administrator with the configured key.
2. Settings: name each location, set its unique access key; add more locations if needed.
3. Stock: allocate opening inventory to each stall. Settings: adjust local pricing, pair offers and purchase costs.
4. Volunteers select their stall and enter its access key. They can sell, see stock/history and reconcile payments, but cannot change prices or allocations.
5. Administrator can view all stalls, export CSV, record transfers and see gross contribution. Refresh retrieves current central data. Pending receipts and unknown costs are flagged. No individual volunteer accounts or offline mode. Sales are single-product transactions; basket checkout and payment settlement/voids are not implemented. Receipts are cumulative per stall for the event, not separate daily closings.
