# Installation — Windows

## Requirements

- Windows 10/11 x64.
- Python 3.12 (target runtime).
- Node.js LTS with npm.
- FFmpeg and FFprobe on PATH.
- Google Cloud OAuth client only if connecting YouTube.

## 1. Extract and create environment

Extract the project to a writable path such as `C:\YouTubeAIStudio`. Open PowerShell there:

```powershell
py -3.12 --version
py -3.12 -m venv .venv
.\.venv\Scripts\Activate.ps1
python -m pip install --upgrade pip
pip install -r backend\requirements.txt
```

If activation is blocked, run `Set-ExecutionPolicy -Scope Process -ExecutionPolicy Bypass` in the current terminal and activate again.

## 2. Install frontend packages

```powershell
cd frontend
npm install
npm run build
cd ..
```

## 3. Install FFmpeg

Install a trusted Windows FFmpeg build, add the directory containing `ffmpeg.exe` and `ffprobe.exe` to PATH, then open a new PowerShell window:

```powershell
ffmpeg -version
ffprobe -version
```

## 4. Configure environment

```powershell
Copy-Item .env.example .env
notepad .env
```

For YouTube publishing:

1. Create a Google Cloud project and enable YouTube Data API v3 and YouTube Analytics API.
2. Configure OAuth consent and add your Google account as a test user if required.
3. Create an OAuth client and configure the exact redirect URI `http://127.0.0.1:8000/api/publishing/oauth/callback` where supported by the selected client type.
4. Save the client JSON outside source control; set `GOOGLE_CLIENT_SECRETS_FILE` to its absolute path.
5. Generate a Fernet key:

```powershell
python -c "from cryptography.fernet import Fernet; print(Fernet.generate_key().decode())"
```

Set the result as `GOOGLE_TOKEN_ENCRYPTION_KEY` in `.env`. Losing this key makes stored OAuth tokens unreadable.

Optional `BRAVE_SEARCH_API_KEY` and `YOUTUBE_API_KEY` enable live search integrations. They are not required for local idea generation or manual research.

## 5. Start and verify

```powershell
.\scripts\start.ps1
```

Dashboard: `http://127.0.0.1:5173`  
API docs: `http://127.0.0.1:8000/docs`  
Readiness: `http://127.0.0.1:8000/api/system/readiness`

## 6. Run tests

```powershell
.\.venv\Scripts\python.exe -m compileall -q backend\app backend\tests
$env:PYTHONPATH = "backend"
python -m pytest backend\tests -q
cd frontend
npm run build
```

## Troubleshooting

- Port busy: stop the existing instance or update backend and Vite ports consistently.
- Database locked: stop the app before restoring/copying the SQLite database.
- FFmpeg unavailable: reopen PowerShell after PATH changes; check `Get-Command ffmpeg,ffprobe`.
- OAuth redirect mismatch: Google Cloud and `.env` redirect URIs must match exactly.
- Google API 403/quota errors: verify enabled APIs, scopes, consent, test-user status and Cloud Console quotas.
- Frontend install failure: check network/proxy/npm registry and rerun `npm install`.
