# WorkforceOS setup guide

This guide takes you from a fresh machine to a running WorkforceOS on your own computer: the PostgreSQL database, the
FastAPI backend and the React frontend. It covers **Ubuntu** and **Windows (through WSL2)**. On Windows, you finish
section 1 and then follow the Ubuntu steps from section 2 onwards.

| You need | Version | Check with |
|---|---|---|
| Python | 3.10 or newer | `python3 --version` |
| Node.js | 20.19 or newer | `node --version` |
| PostgreSQL | a supported release (CI tests 16) | `psql --version` |
| Git | any recent | `git --version` |

## Contents

1. [Windows: install WSL2 and Ubuntu](#1-windows-install-wsl2-and-ubuntu)
2. [Install the tools](#2-install-the-tools)
3. [Create the database](#3-create-the-database)
4. [Get the code](#4-get-the-code)
5. [Set up the backend](#5-set-up-the-backend)
6. [Set up the frontend](#6-set-up-the-frontend)
7. [Sign in](#7-sign-in)
8. [Everyday use](#8-everyday-use)
9. [Run the tests](#9-run-the-tests)
10. [Troubleshooting](#10-troubleshooting)

---

## 1. Windows: install WSL2 and Ubuntu

*Skip this section on Ubuntu.*

WorkforceOS runs on Windows inside **WSL2**, Microsoft's built-in Linux. The app's commands and shell scripts then work
exactly as on Ubuntu, and you use your normal Windows browser and editor.

**Install.** In **PowerShell as Administrator**:

```powershell
wsl --install -d Ubuntu --web-download
```

Restart when asked. The **Ubuntu** app then asks you to create a Linux username and password: `sudo` asks for this
password later. Check with `wsl -l -v`: Ubuntu should be listed with **VERSION 2**.

**If `wsl --install` fails with `Forbidden (403)`** (the automatic download was refused), install by hand:

1. Turn on the two Windows features, then restart:
   ```powershell
   dism.exe /online /enable-feature /featurename:Microsoft-Windows-Subsystem-Linux /all /norestart
   dism.exe /online /enable-feature /featurename:VirtualMachinePlatform /all /norestart
   ```
2. Download `wsl.<version>.x64.msi` (or `arm64` on ARM PCs) from
   [github.com/microsoft/WSL/releases](https://github.com/microsoft/WSL/releases), run it, and check with
   `wsl --version`.
3. Install Ubuntu with `wsl --install -d Ubuntu --web-download`, or from the **Microsoft Store**.

If Ubuntu reports that virtualization is disabled, enable **Intel VT-x** or **AMD SVM** in your PC's BIOS.

**Opening Ubuntu.** Use the **Ubuntu** app, type `wsl` in PowerShell, or in Windows Terminal pick **Ubuntu** from the
**⌄** menu next to **+**. To make **+** open Ubuntu, set *Settings → Startup → Default profile* to Ubuntu.

**Keep the project inside Ubuntu.** Clone it into your Ubuntu home folder (`~/`), never under `C:\` or `/mnt/c/`. On
the Windows side, installs and the app run several times slower, file-change reloading is unreliable, and Windows
line endings break the `.sh` scripts. You can still reach the files from Windows:

* **VS Code:** install the **WSL** extension, then run `code .` in the project folder.
* **File Explorer:** `\\wsl$\Ubuntu\home\<your-linux-username>\WorkforceOS`

**Optional: limit memory.** WSL2 may use up to half your RAM while it runs. To cap it, create
`C:\Users\<you>\.wslconfig` with the lines below, then run `wsl --shutdown`:

```ini
[wsl2]
memory=4GB
```

**Optional: move Ubuntu off drive C:.** Close every Ubuntu window, then in PowerShell (the target drive must be
NTFS, and should be an internal disk):

```powershell
wsl --shutdown
wsl --manage Ubuntu --move D:\WSL\Ubuntu
```

Do not use `--set-sparse true --allow-unsafe`: recent WSL versions disable sparse disks because they can corrupt data.

From here on, every command runs **in the Ubuntu terminal**.

## 2. Install the tools

```bash
sudo apt update && sudo apt install -y git python3-venv python3-pip postgresql
```

Ubuntu's own Node.js is too old, so install Node through **nvm**:

```bash
curl -o- https://raw.githubusercontent.com/nvm-sh/nvm/v0.40.1/install.sh | bash
source ~/.bashrc && nvm install 22
```

## 3. Create the database

Start PostgreSQL. On WSL, it doesn't start by itself, so run this each time you open Ubuntu to work on the app:

```bash
sudo service postgresql start
```

Create the database user and the database. Choose your own password, using **only letters and digits**: characters
such as `@ : / #` break the connection URL in step 5.

```bash
sudo -u postgres psql -c "CREATE USER workforceos WITH PASSWORD 'choose-a-password';"
sudo -u postgres psql -c "CREATE DATABASE workforceos OWNER workforceos;"
```

## 4. Get the code

```bash
cd ~ && git clone https://github.com/230805Abdul/WorkforceOS.git WorkforceOS
```

If the repository is private, Git asks you to sign in: enter your GitHub username, and as the password a
**personal access token** (GitHub → Settings → Developer settings → Personal access tokens). Your GitHub account
password does not work here.

## 5. Set up the backend

Create a Python virtual environment and install the dependencies:

```bash
cd ~/WorkforceOS/backend
python3 -m venv .venv && source .venv/bin/activate
pip install -r requirements.txt
```

Create your settings file from the example:

```bash
cp .env.example .env
nano .env
```

In the `DATABASE_URL` line, replace `your_password_here` with the password from step 3. In nano, move with the arrow
keys, save with **Ctrl+O** then **Enter**, and exit with **Ctrl+X**. Or make the same change in one command:

```bash
sed -i 's/your_password_here/YOUR_PASSWORD/' .env
```

The other settings in `.env` are fine for local development. Each one is explained in the file itself.

Create the tables, load the sample data and create your administrator account:

```bash
alembic upgrade head
python -m app.seed --demo-users
python -m app.create_admin --email you@example.com --name "Your Name"
```

`create_admin` asks for a password twice (nothing appears while you type). The password must be 12 to 128
characters, not a common password, and must not contain your name or e-mail address. A passphrase such as
`blue-river-mango-42` works well.

Start the API:

```bash
uvicorn app.main:app --reload
```

Leave it running. Check it at http://127.0.0.1:8000/api/health: it should report `"status": "ok"`. A warning about
the audit-log key is expected in development; see `AUDIT_HMAC_KEY` in `.env` to set your own.

## 6. Set up the frontend

Open a **second** Ubuntu terminal (on Windows Terminal: **⌄** → **Ubuntu**), then:

```bash
cd ~/WorkforceOS/frontend
npm install
npm run dev
```

## 7. Sign in

Open **http://127.0.0.1:5173** in your browser (on Windows, your normal Windows browser works) and sign in with the
administrator account from step 5.

`--demo-users` also created one account per role, so you can see what each role can do. They all share the password
`WorkforceOS-demo-2026`:

| E-mail | Role |
|---|---|
| `admin@demo.example.com` | Super Administrator |
| `hr.admin@demo.example.com` | HR Administrator |
| `hr.manager@demo.example.com` | HR Manager |
| `recruiter@demo.example.com` | Recruiter |
| `employee@demo.example.com` | Employee |

Demo accounts are for development only: the command refuses to create them when `APP_ENV=production`.

## 8. Everyday use

**Start the app.** Terminal 1 (backend):

```bash
sudo service postgresql start
cd ~/WorkforceOS/backend && source .venv/bin/activate && uvicorn app.main:app --reload
```

Terminal 2 (frontend):

```bash
cd ~/WorkforceOS/frontend && npm run dev
```

Stop either one with **Ctrl+C**.

**Get the latest code**, then apply anything the update needs:

```bash
cd ~/WorkforceOS && git pull
cd backend && source .venv/bin/activate && pip install -r requirements.txt && alembic upgrade head
cd ../frontend && npm install
```

**Sample data:**

| Command (in `backend/`, venv active) | What it does |
|---|---|
| `python -m app.seed` | Load the sample data (safe to run again) |
| `python -m app.seed --remove-sample` | Delete only sample records; your own data stays |
| `python -m app.seed --reset` | Wipe **all** business data, then reload samples (development only) |

**Backups:** `./scripts/backup_db.sh` and `./scripts/restore_db.sh` in `backend/` (see [SECURITY.md](SECURITY.md)).

## 9. Run the tests

The backend tests need nothing extra: by default they use a throw-away SQLite file.

```bash
cd ~/WorkforceOS/backend && source .venv/bin/activate && pytest
```

Some tests run only on PostgreSQL. To run the full suite there, create a separate test database; its name must
contain `test`, so the tests can never wipe your real data:

```bash
sudo -u postgres psql -c "CREATE DATABASE workforceos_test OWNER workforceos;"
TEST_DATABASE_URL=postgresql+psycopg://workforceos:YOUR_PASSWORD@localhost:5432/workforceos_test pytest
```

Frontend unit and component tests (Vitest and Testing Library, in a simulated browser; nothing else needs to run):

```bash
cd ~/WorkforceOS/frontend && npm test
```

Use `npm run test:watch` while you work: it re-runs the affected tests on every save.

End-to-end tests (Playwright) drive a real browser through the running app. They need the backend running with the
demo accounts from step 5 (`python -m app.seed --demo-users`); they start the frontend themselves, or use the one
that's already running. Download the browser once, then run them:

```bash
cd ~/WorkforceOS/frontend
npx playwright install --with-deps chromium
npm run test:e2e
```

The tests sign in and look around; they don't change employees, jobs or any other business data.

Security scanners (bandit, pip-audit, npm audit, and trivy if installed):

```bash
pip install -r requirements-security.txt
cd ~/WorkforceOS && ./scripts/security_scan.sh
```

GitHub runs all of these (backend, frontend and end-to-end tests, the frontend build and the security scanners) on
every push and pull request (`.github/workflows/ci.yml`).

## 10. Troubleshooting

| Problem | Fix |
|---|---|
| `connection refused` on port 5432, or `/api/health` returns 503 | PostgreSQL isn't running: `sudo service postgresql start` |
| `password authentication failed for user "workforceos"` | The password in `DATABASE_URL` in `backend/.env` doesn't match the one from step 3 |
| `.env` is empty when you open it | You opened it before copying it: exit nano, run `cp .env.example .env`, open it again |
| `create_admin`: "Use at least 12 characters. Nothing was changed." | Run it again with a longer password; nothing was created |
| `uvicorn: command not found` or `No module named app` | Activate the venv in `backend/`: `source .venv/bin/activate` |
| `nvm: command not found` | Close and reopen the terminal, or run `source ~/.bashrc` |
| The browser shows the app but every action fails | The backend isn't running: start it in terminal 1 |
| Windows: `wsl --install` says `Forbidden (403)` | Install by hand, as described in [section 1](#1-windows-install-wsl2-and-ubuntu) |
| Windows: `.sh` script fails with `$'\r': command not found` | The project was cloned on the Windows side; clone it again inside Ubuntu (`~/`) |
