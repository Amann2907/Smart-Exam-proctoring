# Production Deployment Guide: AegisProctor Smart Exam Proctoring System

This guide outlines the steps to deploy the React frontend to **Vercel** and the Flask Python backend (with database configurations) to **Render** or **AWS Elastic Beanstalk**.

---

## 1. Backend Deployment (Python Flask)

### A. Deploying to Render
1. **Prepare Code**: Ensure `backend/requirements.txt` contains `opencv-python-headless` (to avoid missing X11 display graphics driver errors on headless servers) and `gunicorn`.
2. **Create Web Service**:
   - Go to [Render Dashboard](https://dashboard.render.com/) and click **New > Web Service**.
   - Connect your GitHub repository.
3. **Environment Settings**:
   - **Language**: `Python`
   - **Build Command**: `pip install -r backend/requirements.txt`
   - **Start Command**: `gunicorn --chdir backend --workers 1 --threads 4 --timeout 120 "app:create_app()"`
4. **Environment Variables**: Add the following in Render UI:
   - `SECRET_KEY`: A secure random hash (32+ bytes).
   - `JWT_SECRET_KEY`: A secure random hash for JWT tokens (32+ bytes).
   - `FERNET_ENCRYPTION_KEY`: 32-byte URL-safe base64 Fernet key for encrypting ERP/OIDC credentials.
   - `CORS_ORIGINS`: Your Vercel frontend origin (e.g., `https://your-app.vercel.app`).
   - `FRONTEND_URL`: `https://your-app.vercel.app`
   - `BACKEND_PUBLIC_URL`: `https://your-api.onrender.com`
   - `STORAGE_PROVIDER`: `s3`, `r2`, or `cloudinary` (plus `STORAGE_BUCKET`, `STORAGE_ENDPOINT`, `STORAGE_REGION`, `STORAGE_ACCESS_KEY`, `STORAGE_SECRET_KEY`) for persistent violation evidence screenshots.
   - `DATABASE_URL`: Full MySQL 8.0+ database URI (e.g., `mysql://user:pass@host:3306/db`). Recommend using a managed MySQL database in production (e.g. Aiven, AWS RDS, Railway).
   - (Alternative) Individual database credentials:
     - `DB_TYPE`: `mysql`
     - `DB_HOST`: Host URL of your MySQL database.
     - `DB_PORT`: `3306`
     - `DB_USER`: Database user.
     - `DB_PASSWORD`: Database password.
     - `DB_NAME`: `smart_proctoring`
5. **Optional Scheduled ERP Sync (Render Cron Job)**:
   - Command: `python3 backend/sync_cli.py` on your desired cron schedule.

> [!WARNING]
> SQLite is enabled by default for zero-config local testing. However, since Render instances have ephemeral filesystems, all local SQLite database changes will be wiped on restart/re-deployment. Setting up a persistent MySQL database (using `DATABASE_URL`) is required for production.

---

## 2. Database Setup (MySQL)

### A. Managed Cloud Database (e.g., Aiven, AWS RDS, PlanetScale)
1. Provision a managed MySQL instance.
2. Run the initialization schema to generate the tables or let the Flask application auto-generate them on launch.
3. Copy the database connection parameters (host, user, password) or the full connection URL and pass it to the backend service via the `DATABASE_URL` environment variable.

---

## 3. Frontend Deployment (React.js + Vite)

### A. Deploying to Vercel
1. **Build Configuration**:
   - Install Vercel CLI or link your repository directly inside the [Vercel Dashboard](https://vercel.com).
   - **Framework Preset**: `Vite`
   - **Root Directory**: `frontend`
   - **Build Command**: `npm run build`
   - **Output Directory**: `dist`
2. **Environment Configuration**:
   - Add an environment variable `VITE_API_URL` under the Vercel Project Settings pointing to your backend hosted Render link (e.g. `https://aegis-proctor-api.onrender.com/api`).
   - Vercel automatically links the `frontend/vercel.json` rewrite file to ensure page refreshing and direct route entries do not result in `404 Not Found` errors.
3. **Deploy**: Vercel will automatically compile the bundle and host it on a secure `https` domain. Note: **Webcam access requires an HTTPS domain** to successfully invoke `getUserMedia()`.

---

## 4. Troubleshooting OpenCV / YOLO Binaries on Cloud VMs

- **OpenCV Errors**: If you encounter `libGL.so.1` missing errors, ensure you are utilizing `opencv-python-headless` instead of `opencv-python`. Headless doesn't look for window GUI dependencies (X11).
- **YOLOv8 Model Weights**: The Ultralytics library will automatically download `yolov8n.pt` (nano version) on first invocation and save it to the current running directory. Make sure the container has write permissions.
