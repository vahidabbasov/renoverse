# Putting Renoverse online (Render, free plan)

You'll set up two free accounts: **Neon** (the online database that keeps your data) and
**Render** (runs the website). Photo storage is optional and can wait.

## 1. Neon — the online database (5 minutes)

Render's free plan erases the server's disk every time it restarts or updates, so the
portal keeps all its data (people, leads, estimates, projects) in Neon instead.
Neon's free plan doesn't expire and doesn't need a card.

1. Go to **neon.tech** → **Sign up** (signing up with GitHub is easiest).
2. Create a project: name it `renoverse`. For **Region**, pick **AWS US East (N. Virginia)**.
3. On the project page, click **Connect**.
4. In the box that opens, **turn off "Connection pooling"**, then click **Copy** next to the
   connection string. It starts with `postgresql://` and ends with `sslmode=require`.
   Keep this tab open; you'll paste it into Render.

## 2. Render — the website (10 minutes)

1. Go to **dashboard.render.com** and sign in (use **GitHub**).
2. Top right: **New** → **Blueprint**.
3. Under **Connect a repository**, find **vahidabbasov/renoverse** and click **Connect**.
   - Not in the list? Click **Configure GitHub** (or **Credentials → Configure**). On the
     GitHub page, under **Repository access**, choose **Only select repositories**, add
     **renoverse**, click **Save**, and go back to Render. It now appears.
4. **Blueprint Name:** `renoverse`. **Branch:** `main`.
5. Render reads the settings file and shows boxes to fill in:

   | Box | What to paste | Where it comes from |
   | --- | --- | --- |
   | `DATABASE_URL` | The Neon connection string | Neon → Connect (step 1) |
   | `ADMIN_USERNAME` | What you'll type to sign in, e.g. `vahid` | You choose |
   | `ADMIN_EMAIL` | Your email | You |
   | `ADMIN_FIRST_NAME` | Your first name | You |
   | `ADMIN_PASSWORD` | A temporary password, 12+ characters | You choose — you'll replace it at first sign-in |
   | `FIRST_STORE_NAME` | Your first showroom, e.g. `Columbia showroom` | You |
   | `FIRST_STORE_CITY` | Its city | You |
   | `AWS_…` (5 boxes) | **Leave empty** for now | Photo storage, later |

6. Click **Deploy Blueprint** (or **Apply**). The first build takes 3–5 minutes. In the
   **Logs** you'll see `Created CEO account` and then `Your service is live`.
7. **Find your real web address:** click **Dashboard** → the **renoverse** service. The
   link is at the top, under the service name, e.g. `https://renoverse-ab12.onrender.com`.
   It may not be `renoverse.onrender.com`: if someone already took that name, Render adds
   a few random letters.
8. Open the link, sign in with `ADMIN_USERNAME` and the temporary password, and choose
   your own password. Afterwards you can delete the `ADMIN_PASSWORD` value under
   **Environment** (the account already exists, so it's no longer needed).

## Good to know

- **Sleeping:** with no visitors for 15 minutes, the free plan goes to sleep. The next
  visit wakes it up and takes about a minute. Fine for trying it out; when staff use it
  every day, upgrade the service to **Starter** in Render (paid).
- **Updates:** every time new code is pushed to `main` on GitHub, Render rebuilds and
  restarts the site automatically (2–4 minutes). Your data stays safe in Neon.
- **Email:** the portal doesn't send email yet. Render's free plan blocks normal email
  sending (SMTP), so future emails (password reset, reminders) will use a free email
  service with a web API, such as Resend or Brevo.
- **Photos:** until photo storage is connected, the Photos tab shows "coming soon".
  To turn it on later, create a free Backblaze B2 bucket and fill in the five `AWS_…`
  boxes under **Environment** (see below).

## Later: photo storage (Backblaze B2, free 10 GB)

1. **backblaze.com** → B2 Cloud Storage → sign up.
2. **Buckets → Create a Bucket:** name like `renoverse-photos-<random>`, **Private**.
   Note the **Endpoint** shown (e.g. `s3.us-east-005.backblazeb2.com`).
3. **Application Keys → Add a New Application Key:** access to that bucket only,
   Read and Write. Copy the **keyID** and **applicationKey** (shown once).
4. In Render → renoverse → **Environment**, fill in:
   - `AWS_STORAGE_BUCKET_NAME` → bucket name
   - `AWS_S3_ENDPOINT_URL` → `https://` + the endpoint
   - `AWS_S3_REGION_NAME` → the middle part of the endpoint, e.g. `us-east-005`
   - `AWS_ACCESS_KEY_ID` → keyID
   - `AWS_SECRET_ACCESS_KEY` → applicationKey
5. **Save, rebuild, and deploy.** The Photos tab now accepts uploads.
