# VaultCloud — Three-PC Demonstration & Ngrok Deployment Guide

This guide documents how to deploy and demonstrate **VaultCloud (CloudSyncVault)** across **three separate physical PCs**, connecting **PC 2 (Frontend)** and **PC 3 (Desktop Sync Agent)** to **PC 1 (Backend + Encrypted Storage + Internal OTP Microservice)** through an **ngrok HTTPS tunnel**.

> [!NOTE]
> **Audience & Scope:** Designed for fresh repository clones on PC 1, PC 2, and PC 3 during a college project demonstration or multi-machine evaluation. Every file path and environment variable listed here matches the actual codebase.

---

## A. Architecture

| PC | Responsibility | Services / Storage | Publicly Exposed? |
|---|---|---|---|
| **PC 1** | Backend, Database Link, Storage & Mail/OTP | Django REST API (`127.0.0.1:8000`), MongoDB Atlas client, Encrypted Blob Storage (`backend/file_storage/`), Secondary Backup (`SECONDARY_BACKUP_ROOT`), Flask Mail/OTP Service (`127.0.0.1:8001`), ngrok HTTP→HTTPS Tunnel | Only Django (`:8000`) via ngrok HTTPS |
| **PC 2** | Web Frontend | React 19 + Vite Dashboard (`:5173`), connected via `VITE_API_BASE_URL` to PC 1's ngrok HTTPS URL | LAN / Browser only |
| **PC 3** | Local Desktop Sync Agent | Python PySide6 Desktop Agent (`app/gui.py`) or CLI daemon (`app/main.py`), Watchdog monitor, local SQLite state (`app/sync_state.db`), local synced files, OS keyring credentials | Outbound client only |

```mermaid
flowchart LR
    subgraph PC3["PC 3 — Local Desktop Agent"]
        Agent["Python Desktop Sync Agent (app/gui.py)"]
        SQLite[("Local State DB (app/sync_state.db)")]
        LocalFS["Local Sync Folder & Tracked Files"]
        Agent <--> SQLite
        Agent <--> LocalFS
    end

    subgraph PC2["PC 2 — Web Frontend"]
        Browser["User / Admin Browser"]
        Vite["React + Vite Dev Server (:5173)"]
        Browser <--> Vite
    end

    subgraph PC1["PC 1 — Backend, Storage & Internal OTP"]
        Ngrok["ngrok HTTPS Tunnel (https://<tunnel>.ngrok-free.app)"]
        Django["Django REST API (127.0.0.1:8000)"]
        OTP["Flask OTP Microservice (127.0.0.1:8001 — INTERNAL ONLY)"]
        EncStore[("Primary Encrypted Storage (backend/file_storage/)")]
        SecBackup[("Secondary Encrypted Backup (D:\\VaultCloudBackup)")]
        Ngrok -->|"HTTP + X-Forwarded-Proto: https"| Django
        Django <-->|"Loopback HTTP + X-Service-Secret"| OTP
        Django <-->|"AES-256-GCM STREAM (VC02)"| EncStore
        Django -->|"Replicated Encrypted Blobs"| SecBackup
    end

    Atlas[("MongoDB Atlas (External TLS)")]
    SMTP["SMTP Provider / Email Gateway (External TLS)"]

    Browser -->|"HTTPS + Bearer JWT + ngrok-skip-browser-warning"| Ngrok
    Agent -->|"HTTPS + Bearer JWT + ngrok-skip-browser-warning"| Ngrok
    Agent -.->|"Forgot Password / Open Web Drive"| Vite
    Django <-->|"mongodb+srv:// (MONGO_URI)"| Atlas
    OTP -->|"SMTP STARTTLS/SSL"| SMTP
```

### Key Architectural Security Boundaries
- **Internal-Only OTP Service:** `mail_otp_server` binds to `127.0.0.1:8001` inside PC 1. Django calls it over local loopback (`OTP_SERVER_URL=http://127.0.0.1:8001`) using the shared `OTP_SERVICE_SECRET` header (`X-Service-Secret`). Never open a public ngrok tunnel for port `8001`.
- **Single-Point Encryption Key Management:** `FILE_ENCRYPTION_KEK` stays exclusively in PC 1's `backend/.env`. All uploaded files are envelope-encrypted on PC 1 with per-file 256-bit DEKs (`VC02` STREAM AES-256-GCM). PC 2 and PC 3 never hold the KEK or raw storage blobs.
- **Separate Master Admin Auth:** `/Admin` uses passwordless single-use 6-digit email OTP authentication backed by `ADMIN_EMAIL` and `ADMIN_JWT_SIGNING_KEY` on PC 1.

---

## B. Prerequisites

| Requirement | PC 1 (Backend) | PC 2 (Frontend) | PC 3 (Desktop Agent) |
|---|---|---|---|
| **Git** | Required | Required | Required |
| **Python 3.10+** (`3.12` tested) | **Required** (with `venv`) | Not required | **Required** (with `venv`) |
| **Node.js 18+ & npm** (`Node 20+/22+` recommended) | Not required | **Required** | Not required |
| **ngrok CLI + Authtoken** | **Required** | Optional | Not required |
| **MongoDB Atlas** access + allowlisted PC 1 IP | **Required** | Not required | Not required |
| **SMTP Credentials** (e.g., Gmail App Password) | **Required** | Not required | Not required |

### Dependency Manifests by PC
- **PC 1 Backend (`backend/requirements.txt`):** `django`, `djangorestframework`, `djangorestframework-simplejwt`, `mongoengine`, `pymongo`, `cryptography`, `argon2-cffi`, `django-cors-headers`, `python-dotenv`, `python-dateutil`, `phonenumbers`, `requests`, `PyJWT`, `gunicorn`, `pytest`, `pytest-django`.
- **PC 1 OTP Microservice (`mail_otp_server/requirements.txt`):** `Flask`, `flask-cors`, `pydantic`, `python-dotenv`, `twilio`, `pytest`.
- **PC 2 Frontend (`frontend/package.json`):** `react`, `react-dom`, `axios`, `lucide-react`, `libphonenumber-js`, `vite`, `@vitejs/plugin-react`, `oxlint`.
- **PC 3 Desktop Agent (`app/requirements.txt`):** `watchdog`, `requests`, `tenacity`, `PyJWT`, `python-dotenv`, `keyring`, `PySide6`.

---

## C. Exact Configuration Locations

| PC | Exact File Path | Variables to Edit / Verify | Purpose | Changes When ngrok URL Rotates? |
|---|---|---|---|---|
| **PC 1** | `backend/.env` | `MONGO_URI`, `SECRET_KEY`, `JWT_SIGNING_KEY`, `FILE_ENCRYPTION_KEK`, `DEBUG`, `ALLOWED_HOSTS`, `NGROK_ALLOWED_HOST_SUFFIXES`, `CORS_ALLOWED_ORIGINS`, `CSRF_TRUSTED_ORIGINS`, `STORAGE_ROOT`, `SECONDARY_BACKUP_ROOT`, `MAX_UPLOAD_SIZE_BYTES`, `OTP_SERVER_URL`, `OTP_SERVICE_SECRET`, `ADMIN_JWT_SIGNING_KEY`, `ADMIN_EMAIL` | Django API, MongoDB Atlas, CORS/Host rules, KEK encryption paths, internal OTP link, `/Admin` OTP config | **No** (if `NGROK_ALLOWED_HOST_SUFFIXES=.ngrok-free.app,.ngrok-free.dev` is set) |
| **PC 1** | `mail_otp_server/.env` | `HOST`, `PORT`, `DEBUG`, `OTP_SERVICE_SECRET`, `OTP_EXPIRATION_SECONDS`, `OTP_MAX_ATTEMPTS`, `OTP_RESEND_COOLDOWN_SECONDS`, `SMTP_HOST` (or `SMTP_SERVER`), `SMTP_PORT`, `SMTP_USERNAME`, `SMTP_PASSWORD`, `SMTP_USE_TLS`, `SMTP_USE_SSL`, `SMTP_TIMEOUT`, `SMTP_FROM_EMAIL`, `SMTP_FROM_NAME` | Internal Flask OTP service bind & SMTP delivery | **No** |
| **PC 2** | `frontend/.env` | `VITE_API_BASE_URL` (optional: `VITE_MAX_UPLOAD_SIZE_BYTES`, `VITE_NGROK_SKIP_BROWSER_WARNING`) | React/Vite API & admin API endpoint targeting PC 1 ngrok URL (`/api`) | **YES** (update URL + restart Vite) |
| **PC 3** | `app/.env` | `VAULTCLOUD_BACKEND_URL`, `VAULTCLOUD_WEB_URL`, `VAULTCLOUD_REQUEST_TIMEOUT`, `VAULTCLOUD_UPLOAD_TIMEOUT` | Desktop agent API target (PC 1 ngrok URL `/api`) & web redirect URL (PC 2 frontend URL) | **YES** (`VAULTCLOUD_BACKEND_URL` + restart agent) |

> [!TIP]
> **Optional Defaults:** `VAULTCLOUD_REQUEST_TIMEOUT` defaults to `30`s, `VAULTCLOUD_UPLOAD_TIMEOUT` defaults to `120`s, `MAX_UPLOAD_SIZE_BYTES` and `VITE_MAX_UPLOAD_SIZE_BYTES` default to `104857600` (100 MB), `STORAGE_ROOT` defaults to `backend/file_storage`, and `SECONDARY_BACKUP_ROOT` defaults to `D:\VaultCloudBackup`. `frontend/vite.config.js` already binds `server: { host: true, port: 5173 }`.

---

## D. PC 1 — Backend, Storage & Internal OTP Setup

PC 1 requires **three active terminals** during the demonstration:
- **Terminal 1:** Internal Mail & OTP Microservice (`127.0.0.1:8001`)
- **Terminal 2:** Django REST API (`127.0.0.1:8000`)
- **Terminal 3:** ngrok Tunnel (`ngrok http 8000`)

### 1. Clone and Create Virtual Environment (One-Time)
```powershell
git clone https://github.com/adityaB-code100/File_Backup_Sync.git
cd File_Backup_Sync
python -m venv venv
.\venv\Scripts\Activate.ps1
pip install -r backend\requirements.txt
pip install -r mail_otp_server\requirements.txt
```

### 2. Configure MongoDB Atlas Access (One-Time)
1. In MongoDB Atlas → **Network Access**, ensure PC 1's current public IP address (or temporary demo range) is allowlisted.
2. Copy your `mongodb+srv://...` connection string (Database User must have read/write access to `cloud_storage_db`).

### 3. Configure `backend/.env`
```powershell
Copy-Item backend\.env.example backend\.env
```
Generate strong local secrets in PowerShell:
```powershell
python -c "import os, base64, secrets; print('FILE_ENCRYPTION_KEK=', base64.b64encode(os.urandom(32)).decode()); print('JWT_SIGNING_KEY=', secrets.token_urlsafe(32)); print('ADMIN_JWT_SIGNING_KEY=', secrets.token_hex(32)); print('OTP_SERVICE_SECRET=', secrets.token_urlsafe(28))"
```
Edit `backend/.env` (top banner marks **PC 1 CONFIGURATION**):
```env
MONGO_URI=mongodb+srv://<db_user>:<db_password>@<cluster>.mongodb.net/cloud_storage_db?retryWrites=true&w=majority
SECRET_KEY=<generated-django-secret-key>
JWT_SIGNING_KEY=<generated-jwt-signing-key>
FILE_ENCRYPTION_KEK=<generated-32-byte-base64-kek>
DEBUG=True

ALLOWED_HOSTS=localhost,127.0.0.1
NGROK_ALLOWED_HOST_SUFFIXES=.ngrok-free.app,.ngrok-free.dev
CORS_ALLOWED_ORIGINS=http://localhost:5173,http://127.0.0.1:5173
CSRF_TRUSTED_ORIGINS=https://*.ngrok-free.app,https://*.ngrok-free.dev

STORAGE_ROOT=./file_storage
SECONDARY_BACKUP_ROOT=D:\VaultCloudBackup
MAX_UPLOAD_SIZE_BYTES=104857600

OTP_SERVER_URL=http://127.0.0.1:8001
OTP_SERVICE_SECRET=<exact-same-secret-as-mail_otp_server>

ADMIN_JWT_SIGNING_KEY=<generated-admin-jwt-key>
ADMIN_EMAIL=<your-admin-email@example.com>
ADMIN_BOOTSTRAP_USERNAME=Admin
```
> [!NOTE]
> If you set `DEBUG=False` on PC 1, also add PC 2's exact LAN origin (for example `http://192.168.1.50:5173`) to `CORS_ALLOWED_ORIGINS` and keep exact ngrok hostnames in `ALLOWED_HOSTS` / `NGROK_ALLOWED_HOST_SUFFIXES`. Note that when `DEBUG=False`, Django enables `SECURE_SSL_REDIRECT=True`; because ngrok terminates TLS and sends `X-Forwarded-Proto: https` (matching `SECURE_PROXY_SSL_HEADER` in `backend/cloud_storage/settings.py`), local `http://localhost:8000` curl tests would redirect to HTTPS unless `DEBUG=True`. For ngrok demonstration, `DEBUG=True` or HTTPS-via-ngrok works seamlessly.

### 4. Configure Internal OTP Service (`mail_otp_server/.env`)
```powershell
Copy-Item mail_otp_server\.env.example mail_otp_server\.env
```
Edit `mail_otp_server/.env`:
- Ensure `HOST=127.0.0.1` and `PORT=8001` (internal only).
- Ensure `OTP_SERVICE_SECRET` **matches** `backend/.env` character-for-character.
- Set valid SMTP credentials (`SMTP_HOST=smtp.gmail.com`, `SMTP_PORT=587`, `SMTP_USE_TLS=True`, `SMTP_USERNAME`, `SMTP_PASSWORD` [Gmail App Password], `SMTP_FROM_EMAIL`).

### 5. Run Migrations, System Checks & Master Admin Bootstrap
Run inside your activated `venv`:
```powershell
python backend\manage.py check
python backend\manage.py migrate
python backend\manage.py bootstrap_admin
```
- `check` verifies Django settings and loads MongoDB/encryption configuration (`0 silenced` issues).
- `migrate` prepares Django SQLite tables (including `admin_panel` audit logs, sessions, and `AdminLoginOTP`).
- `bootstrap_admin` links/creates the passwordless superuser for `ADMIN_EMAIL`.

### 6. Start Services on PC 1
- **Terminal 1 (Internal Mail & OTP Server):**
  ```powershell
  .\venv\Scripts\Activate.ps1
  python mail_otp_server\run.py
  ```
- **Terminal 2 (Django REST API):**
  ```powershell
  .\venv\Scripts\Activate.ps1
  python backend\manage.py runserver 127.0.0.1:8000
  ```
- **Terminal 3 (ngrok HTTPS Tunnel):**
  ```powershell
  ngrok http 8000
  ```
  Copy the HTTPS Forwarding URL shown by ngrok (e.g., `https://abc123.ngrok-free.app`). **Do not expose port `8001`**.

### 7. Verify Backend & OTP Health on PC 1
```powershell
Invoke-RestMethod http://127.0.0.1:8001/health
python mail_otp_server\diagnose_smtp.py --to <your-test-email@example.com>
```
Check Terminal 3 / `http://127.0.0.1:4040` on PC 1 to confirm the ngrok tunnel is active.

---

## E. PC 2 — Frontend Setup

PC 2 runs the React + Vite frontend (`frontend/`). Only **one terminal** is needed on PC 2.

### 1. Clone & Install Dependencies
```powershell
git clone https://github.com/adityaB-code100/File_Backup_Sync.git
cd File_Backup_Sync\frontend
npm install
```

### 2. Configure `frontend/.env`
```powershell
Copy-Item .env.example .env
```
Edit `frontend/.env` with PC 1's ngrok HTTPS URL **including `/api`** (no trailing slash):
```env
VITE_API_BASE_URL=https://abc123.ngrok-free.app/api
```

### 3. Start Vite Server
```powershell
npm run dev
```
`frontend/vite.config.js` configures `server: { host: true, port: 5173 }`, so Vite listens on both `http://localhost:5173` (locally on PC 2) and `http://<PC2-LAN-IP>:5173` (for PC 3 LAN access if needed; allow TCP port `5173` in PC 2 Windows Firewall if accessing from PC 3).

> [!IMPORTANT]
> Vite reads `frontend/.env` at server startup/build time. Whenever PC 1's ngrok URL changes, update `frontend/.env`, press `Ctrl+C`, and re-run `npm run dev`.

### 4. Verify Frontend Connectivity
1. Open `http://localhost:5173` on PC 2.
2. Open Browser DevTools (`F12`) → **Network** tab.
3. Submit a login/registration request and confirm XHR requests hit `https://abc123.ngrok-free.app/api/...` with `200`/`201` responses (no CORS errors or `DisallowedHost` `400`).

---

## F. PC 3 — Desktop Agent Setup

PC 3 runs the Python PySide6 Desktop Sync Agent (`app/gui.py`).

### 1. Clone & Install Dependencies
```powershell
git clone https://github.com/adityaB-code100/File_Backup_Sync.git
cd File_Backup_Sync
python -m venv venv
.\venv\Scripts\Activate.ps1
pip install -r app\requirements.txt
```

### 2. Configure `app/.env`
```powershell
Copy-Item app\.env.example app\.env
```
Edit `app/.env` on PC 3:
```env
VAULTCLOUD_BACKEND_URL=https://abc123.ngrok-free.app/api
VAULTCLOUD_WEB_URL=http://<PC2-LAN-IP>:5173
VAULTCLOUD_REQUEST_TIMEOUT=30
VAULTCLOUD_UPLOAD_TIMEOUT=120
```
- **Do NOT leave `VAULTCLOUD_BACKEND_URL` or `VAULTCLOUD_WEB_URL` pointing to `localhost` on PC 3.** `VAULTCLOUD_WEB_URL` controls the browser window opened by **Forgot Password?** and **Open Web Drive**.

### 3. Verify Environment Resolution Before Launching
```powershell
python -c "from app import config; print('BACKEND:', config.get_backend_url()); print('WEB:', config.get_web_url())"
```
Confirm `BACKEND` prints `https://abc123.ngrok-free.app/api` and `WEB` prints PC 2's URL.

### 4. Launch the Desktop Agent
```powershell
python app\gui.py
```
Sign in with your VaultCloud account, choose a local sync folder (or keep the default `synced_folder/`), and verify the status badge transitions to **Connected**.

---

## G. Complete Demonstration Test Checklist

| # | Step | Action | Expected Result | How to Verify |
|---|---|---|---|---|
| 1 | Open Frontend (PC 2) | Browse to `http://localhost:5173` on PC 2 | Login / landing screen loads cleanly | No console errors in `F12` DevTools |
| 2 | Normal User Auth (PC 2) | Register new account + verify email OTP, or log in | Real OTP arrives via email; JWT issued; file dashboard loads | DevTools shows `POST https://<ngrok>/api/auth/...` returning `200`/`201` |
| 3 | Launch Desktop Agent (PC 3) | Run `python app\gui.py` on PC 3 | Single `VaultCloud — Desktop Sync Agent` window appears | Tray icon visible; status `Authentication Required` initially |
| 4 | Agent Login (PC 3) | Log in with same normal user credentials | Agent authenticates against PC 1 ngrok URL & becomes `Connected` | Dashboard KPIs & email shown; PC 1 terminal logs `POST /api/auth/login/` |
| 5 | Upload from Web (PC 2) | Upload `demo_from_web.txt` on PC 2 | File appears in PC 2 dashboard file list | Status encrypted & saved on PC 1; PC 1 ngrok log shows `POST /api/files/` |
| 6 | Auto-Sync to Desktop (PC 3) | Wait <=30s (or click **Sync Now**) on PC 3 | `demo_from_web.txt` downloads to PC 3 sync folder with matching text | Check file in PC 3 sync folder & **Sync Activity** log |
| 7 | Modify Local File (PC 3) | Edit `demo_from_web.txt` in PC 3 sync folder and save | Watchdog detects change cleanly and uploads updated version | Check **Sync Activity** on PC 3 (`File updated`) |
| 8 | Verify Update Reaches PC 1 & PC 2 | Refresh / view `demo_from_web.txt` on PC 2 | Updated content + incremented version appear on PC 2 | Download or inspect Version History in PC 2 |
| 9 | Download & Upload Round-Trip | Upload a binary/PDF from PC 3; download it on PC 2 | Exact bytes and filename preserved | Open downloaded file on PC 2 to verify integrity |
| 10 | Simultaneous Conflict Test | Pause PC 3 sync, edit same file on both PC 2 & PC 3, then **Resume Sync** on PC 3 | Server returns `409 Conflict`; PC 3 preserves local conflict copy and downloads cloud version | Open **Conflicts** tab on PC 3; verify both file versions remain intact |
| 11 | Account Isolation Test | Log out on PC 3 and log in as User B | User B cannot see or upload/overwrite User A's files | PC 3 file list only shows User B files; User A's tracked paths never cross accounts |
| 12 | Normal User Email OTP | Trigger password reset or registration OTP on PC 2 | OTP email arrives via PC 1 SMTP (`mail_otp_server`) | Verification succeeds within 5 minutes |
| 13 | Master Admin Email OTP (`/Admin`) | Visit `http://localhost:5173/Admin` on PC 2, enter `ADMIN_EMAIL`, click **Send OTP**, enter 6-digit code | 6-digit single-use OTP arrives at `ADMIN_EMAIL`; verifying opens Admin Console | Overview shows real MongoDB/storage/sync stats from PC 1 |
| 14 | Pause, Logout & Expiry | Click **Pause Sync** repeatedly, then **Sign Out** / test expired session | Clicking Pause pauses cleanly without spawning extra blank `VaultCloud` windows; Logout returns to Login screen cleanly | Visual window count stays 1; tray `Exit VaultCloud` terminates cleanly |
| 15 | Verify Encrypted Storage (PC 1) | Open PC 1 `backend\file_storage\` (and `SECONDARY_BACKUP_ROOT`) in File Explorer | Files stored as content-addressed `.enc` encrypted blobs (`VC02` header), never readable plaintext | Opening a `.enc` file in Notepad shows binary ciphertext, not plaintext |
| 16 | Restart Desktop Agent (PC 3) | Quit and relaunch `python app\gui.py` on PC 3 | Session/keyring restores cleanly (`Connected`), SQLite state intact, no duplicate uploads | Check **My Files** & `Sync Activity` cleanly show existing tracked files |

---

## H. Troubleshooting

| Symptom | Cause | Resolution |
|---|---|---|
| **ngrok URL rotated after restart** | Free ngrok assigns a new subdomain each start | Update `VITE_API_BASE_URL` in PC 2 `frontend/.env` + restart Vite; update `VAULTCLOUD_BACKEND_URL` in PC 3 `app/.env` + restart Desktop Agent. PC 1 needs no `.env` change if `NGROK_ALLOWED_HOST_SUFFIXES` matches. |
| **HTTP `400` (`DisallowedHost`)** | Request `Host` header is missing from `ALLOWED_HOSTS` / `NGROK_ALLOWED_HOST_SUFFIXES` | Add `.ngrok-free.app,.ngrok-free.dev` to `NGROK_ALLOWED_HOST_SUFFIXES` (or exact host to `ALLOWED_HOSTS`) in PC 1 `backend/.env` and restart Django. |
| **CORS blocked in PC 2 browser** | `DEBUG=False` on PC 1 without PC 2's browser origin in `CORS_ALLOWED_ORIGINS` | Add PC 2's exact origin (`http://localhost:5173`, `http://<PC2-LAN-IP>:5173`) to `CORS_ALLOWED_ORIGINS` in PC 1 `backend/.env` and restart Django. |
| **CSRF `403 Forbidden`** | HTTPS origin missing from `CSRF_TRUSTED_ORIGINS` | Ensure `CSRF_TRUSTED_ORIGINS=https://*.ngrok-free.app,https://*.ngrok-free.dev` (plus PC 2 origin) is in `backend/.env` and restart Django. |
| **`401 Unauthorized` refresh loop** | Expired/mismatched `JWT_SIGNING_KEY` or `VITE_API_BASE_URL` missing `/api` | Verify `VITE_API_BASE_URL` ends with `/api`, clear browser `localStorage`, and sign in again. |
| **`403 Forbidden` on `/Admin`** | Signed in as normal user or wrong admin email | Log out normal user if needed; enter exact `ADMIN_EMAIL` configured in PC 1 `backend/.env`. |
| **`404 Not Found`** | Wrong path or missing `/api` suffix | Confirm `VITE_API_BASE_URL` and `VAULTCLOUD_BACKEND_URL` end cleanly with `/api` (no trailing slash). |
| **ngrok `ERR_NGROK_3200` / `502 Bad Gateway`** | ngrok or Django on PC 1 is stopped | Verify Terminal 2 (`runserver 127.0.0.1:8000`) and Terminal 3 (`ngrok http 8000`) are running on PC 1. |
| **HTML warning page instead of JSON** | Free ngrok interstitial blocking non-browser or missing header | Code automatically injects `ngrok-skip-browser-warning: true` when URL contains `ngrok`; verify URL includes `ngrok` or set `VITE_NGROK_SKIP_BROWSER_WARNING=true` / `VAULTCLOUD_NGROK_SKIP_WARNING=true`. |
| **MongoDB Atlas connection error** | Wrong `MONGO_URI` or PC 1 public IP not allowlisted in Atlas | Check PC 1 public IP in Atlas **Network Access** and verify `MONGO_URI` credentials in `backend/.env`. |
| **SMTP failure (`SMTPAuthenticationError` / timeout)** | Wrong Gmail App Password or blocked port `587` | Regenerate 16-char Google App Password, check `SMTP_USERNAME` / `SMTP_PASSWORD` in PC 1 `mail_otp_server/.env`, test with `diagnose_smtp.py`. |
| **OTP service unavailable (`Could not connect to OTP service`)** | Terminal 1 (`mail_otp_server`) down or mismatched `OTP_SERVICE_SECRET` | Start `python mail_otp_server\run.py` on PC 1 and verify `OTP_SERVICE_SECRET` matches in both `backend/.env` and `mail_otp_server/.env`. |
| **Desktop agent still hits `localhost`** | `app/.env` missing or OS env var overriding it | Ensure `app/.env` exists on PC 3 with `VAULTCLOUD_BACKEND_URL=https://...` and check `$env:VAULTCLOUD_BACKEND_URL` is not set to an old value. |
| **Upload failure (`413` / timeout)** | File > 100 MB or slow link over ngrok | Test files `<= 100 MB` (`MAX_UPLOAD_SIZE_BYTES=104857600`) or raise `VAULTCLOUD_UPLOAD_TIMEOUT` in `app/.env`. |

---

## I. Security & Demonstration Limitations

- **Why ngrok Is Used:** Provides instant HTTPS termination on dynamic college/residential networks without configuring router port forwarding, DNS, or Let's Encrypt certificates on PC 1. Free ngrok subdomains are ephemeral and reset when ngrok restarts.
- **Why OTP Service Must Stay Internal:** `mail_otp_server` has no user-facing rate limiting by browser session and sends raw SMTP mail when presented with `X-Service-Secret`; binding it strictly to `127.0.0.1:8001` ensures only PC 1's Django server can trigger OTP emails.
- **PC 1 Availability Requirement:** Because encrypted blobs (`backend/file_storage/`), encryption key (`FILE_ENCRYPTION_KEK`), Django API, ngrok, and `mail_otp_server` live on PC 1, PC 1 must stay powered on, awake (disable sleep), and connected for PC 2 and PC 3 to work.
- **Configuration Reload Rules:**
  - Changing `backend/.env` → restart Django (`Terminal 2`).
  - Changing `mail_otp_server/.env` → restart OTP server (`Terminal 1`).
  - Changing `frontend/.env` → restart Vite (`npm run dev`).
  - Changing `app/.env` → restart Desktop Agent (`python app\gui.py`).
- **Not Production-Ready As-Is:** Using `python manage.py runserver`, `DEBUG=True`, ephemeral ngrok URLs, and single-machine disk storage (`D:\VaultCloudBackup` alongside local storage) is suitable for college demonstration only. Production deployment requires Gunicorn/WSGI behind Nginx/Caddy, `DEBUG=False`, managed TLS domains, rotated secrets, and independent offsite blob/backup storage.
