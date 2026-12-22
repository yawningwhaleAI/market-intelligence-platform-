# Scoutwise

Scoutwise is a founder-focused market-intelligence workspace. Users create an account first, save a research plan as they work, estimate scan cost, launch selected Apify actors, and return to saved product observations and past scans.

## Local setup

1. Create a Supabase project and apply the migrations in `supabase/migrations/` in order. The research-execution migration has already been applied to the connected Scoutwise Supabase project.
2. Copy `.env.example` to `.env` in this repository root. Set `SUPABASE_URL`, `SUPABASE_ANON_KEY`, and a URL-safe base64 encryption key containing 32 random bytes. Optional OpenRouter and Gemini keys are only used on the server.
3. Install the pinned requirements in a Python 3.12 environment.
4. Start the app with `uvicorn index:app --reload --port 8000`.

Apify connections require the encryption key to be configured. User tokens are validated with Apify and encrypted before storage. The database uses the signed-in user's Supabase JWT and row-level security; no service-role key is used by the app.

## Current scope

- Research drafts autosave to `research_projects`; signing in later reloads the user's plans.
- Scan batches and actor runs are saved, configured Apify actors are started, and returned raw items plus normalized fields are persisted in `market_observations`.
- The results page shows a competitor price comparison built from the scan's saved rows: brand price ranges (lowest/median/highest, discount off MRP, price per 100 g/ml), a platform × locality view (median price, stock share, cheapest listing), and price gaps for the same product across localities or platforms. The full row table (product/brand, pack size, price/MRP, rating, stock, locality) stays under "All rows", and every scan can be downloaded as CSV.
- Products are matched across platforms by brand, name and pack size. This is a heuristic, so each match keeps its product links. When an actor returns no brand, the brand is read from the title and marked "inferred".
- Email confirmation can establish the Scoutwise HTTP-only session; login resumes the user's workspace.
- Result status and dataset import currently refresh when a user opens a scan. There is no scheduled background poller yet.
- Amazon and Flipkart use national scope. Quick-commerce localities are starter suggestions from the supplied project material, not verified serviceability or dark-store-density data.
- Blinkit needs coordinates for each chosen locality; Zepto accepts the locality list in one actor run; Instamart is limited to configured city mappings.
- Cost figures use each actor's listed Apify pay-per-result price at the free tier (checked 21 Dec 2026) plus start fees, with a 1.5× buffer. Amazon's current price could not be confirmed and still uses the September pilot rate. Actual Apify charges can vary.
- The estimate flags localities an actor cannot take (Blinkit needs coordinates, which only the Delhi NCR starter localities have; Instamart only accepts its own city list) and blocks the scan until they are removed.
- Provider suggestions fall back to editable built-in category templates.

## Deploying to Vercel

Vercel detects the FastAPI app from `requirements.txt` and `index.py`; `.python-version` pins Python 3.12. The frontend lives in `web/` (not `public/`, which Vercel serves separately) and is mounted at `/static`.

1. Import the repository as a Vercel project (framework preset: FastAPI).
2. In Project Settings → Environment Variables, add `SUPABASE_URL`, `SUPABASE_ANON_KEY` (or connect Supabase from the Vercel Marketplace; its `SCOUTWISE_SUPABASE_URL` and `SCOUTWISE_SUPABASE_ANON_KEY` names are also read), `SCOUTWISE_CREDENTIAL_ENCRYPTION_KEY`, and `SCOUTWISE_SITE_URL` set to the deployment's https URL. Do not set `ENVIRONMENT=development` there: production cookies must be `Secure`. Optional: the AI provider keys and `SCOUTWISE_DEFAULT_RUN_CAP_USD`.
3. In Supabase → Authentication → URL Configuration, add `<SCOUTWISE_SITE_URL>/auth/callback` to the redirect URLs.
4. Keep the same encryption key across deployments, or saved Apify connections can no longer be decrypted and users must reconnect.

## Checks

Run `python -m unittest discover -s tests -p "test_*.py"` from the repository root.

