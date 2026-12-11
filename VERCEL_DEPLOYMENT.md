# Vercel Frontend Deployment Guide

## Prerequisites

- GitHub repository: https://github.com/Amann2907/Smart-Exam-proctoring
- Render backend URL (you need to provide this after Render deployment completes)
- Vercel account (free tier available at https://vercel.com)

---

## Step-by-Step Deployment to Vercel

### 1. Import Project to Vercel

1. **Go to Vercel Dashboard:**
   - Visit: https://vercel.com/new
   - Sign in with GitHub (recommended for auto-deployment)

2. **Import Repository:**
   - Click **"Import Git Repository"**
   - Search for or select: `Amann2907/Smart-Exam-proctoring`
   - Click **"Import"**

### 2. Configure Build Settings

On the import configuration page, set:

**Framework Preset:**
```
Vite
```

**Root Directory:**
```
frontend
```
**Important:** Click "Edit" next to Root Directory and set it to `frontend`

**Build Command:**
```
npm run build
```
(Should be auto-detected by Vercel)

**Output Directory:**
```
dist
```
(Should be auto-detected by Vercel)

**Install Command:**
```
npm ci
```
(Should be auto-detected by Vercel)

### 3. Configure Environment Variables

**CRITICAL:** Add this environment variable before deploying:

**Variable Name:**
```
VITE_API_URL
```

**Value (UPDATE with your actual Render backend URL):**
```
https://aegis-proctor-backend.onrender.com/api
```

**Replace `aegis-proctor-backend` with your actual Render service name!**

**Environments to include:**
- ✅ Production
- ✅ Preview
- ✅ Development

**How to find your Render backend URL:**
1. Go to your Render dashboard: https://dashboard.render.com
2. Click on your backend service (aegis-proctor-backend)
3. Copy the URL shown at the top (e.g., `https://aegis-proctor-backend.onrender.com`)
4. Add `/api` to the end: `https://aegis-proctor-backend.onrender.com/api`

### 4. Deploy

Click **"Deploy"**

Vercel will:
- Clone the repository
- Navigate to `frontend/` directory
- Run `npm ci` to install dependencies
- Run `npm run build` to create production bundle
- Deploy the `dist/` directory
- Provide you with a URL like: `https://your-project.vercel.app`

**First deployment takes ~3-5 minutes**

---

## Post-Deployment: Update Render Backend CORS

**CRITICAL:** After Vercel deployment, you MUST update the Render backend to allow requests from your Vercel domain.

### Get Your Vercel Domain

After deployment completes, Vercel shows your domain:
```
https://smart-exam-proctoring.vercel.app
```
(Your actual domain will be different)

### Update Render Backend Environment Variables

1. **Go to Render Dashboard:**
   - Visit: https://dashboard.render.com
   - Click on your backend service

2. **Navigate to Environment Tab**

3. **Update These Variables:**

   **CORS_ORIGINS:**
   ```
   https://your-vercel-domain.vercel.app
   ```
   
   **FRONTEND_URL:**
   ```
   https://your-vercel-domain.vercel.app
   ```

4. **Click "Save Changes"**
   - Render will automatically redeploy the backend (~2-3 minutes)

### Multiple Domains (Optional)

If you want to allow multiple domains (Vercel + local dev):
```
CORS_ORIGINS=https://your-vercel-domain.vercel.app,http://localhost:5173
```

---

## Verification Steps

### 1. Check Vercel Deployment

**Visit your Vercel URL:**
- You should see the AegisProctor landing page
- Check browser console (F12) for errors
- Look for any CORS errors (these mean backend CORS needs updating)

### 2. Test Login

1. Click **"Sign In"** on landing page
2. Enter credentials:
   - **Student:** `student@exam.com` / `password123`
   - **Admin:** `admin@exam.com` / `password123`
3. Should redirect to dashboard

**If login fails:**
- Open browser console (F12 → Console)
- Look for network errors
- Common issues:
  - CORS error → Update backend CORS_ORIGINS
  - 404 error → Check VITE_API_URL is correct
  - Connection refused → Verify Render backend is running

### 3. Verify CSE BTech Exam

After logging in as student:
1. Navigate to dashboard
2. Check "Assigned Examinations" section
3. Should see: **"CSE BTech Core Subjects Examination"**
4. Click "Enter Exam"
5. Complete system checks (webcam, mic, face verification)
6. Verify exam loads with 50 questions

### 4. Test API Connection

**Method 1: Browser Console**
```javascript
// Open browser console on your Vercel site
fetch('https://aegis-proctor-backend.onrender.com/health')
  .then(r => r.json())
  .then(d => console.log(d))
```

Expected response:
```json
{"status": "healthy", "version": "2.0", "time": "..."}
```

**Method 2: Command Line**
```bash
curl https://aegis-proctor-backend.onrender.com/health
```

---

## Troubleshooting

### CORS Errors in Browser Console

**Error:**
```
Access to fetch at 'https://...onrender.com/api/...' from origin 'https://...vercel.app' 
has been blocked by CORS policy
```

**Solution:**
1. Update `CORS_ORIGINS` in Render backend environment
2. Must include full Vercel URL with https://
3. No trailing slash
4. Save and wait for backend to redeploy

### 404 Errors on Page Refresh

**Problem:** Direct navigation to routes like `/student/dashboard` returns 404

**Solution:** Already handled! `frontend/vercel.json` contains:
```json
{
  "rewrites": [
    { "source": "/(.*)", "destination": "/index.html" }
  ]
}
```
This ensures all routes go through React Router.

### Blank Page After Deployment

**Check:**
1. Vercel build logs (Dashboard → Deployment → View Function Logs)
2. Browser console for JavaScript errors
3. Network tab for failed API requests
4. Verify `VITE_API_URL` environment variable is set correctly

### API Returns 404 or 500

**Check:**
1. Render backend is running (green "Live" status)
2. `VITE_API_URL` ends with `/api` (not `/api/v2`)
3. Backend health endpoint works: `https://your-backend.onrender.com/health`

### Webcam/Microphone Not Working

**Cause:** Browser security requires HTTPS for media access

**Solution:** Already handled - Vercel provides HTTPS automatically ✅

---

## Environment Variables Reference

### Frontend (Vercel)

| Variable | Value | Required |
|----------|-------|----------|
| `VITE_API_URL` | `https://your-backend.onrender.com/api` | ✅ Yes |

**Note:** All `VITE_` variables are **PUBLIC** and embedded in the client bundle. Never put secrets here!

### Backend (Render) - UPDATE AFTER VERCEL DEPLOYMENT

| Variable | Example Value | Required |
|----------|---------------|----------|
| `CORS_ORIGINS` | `https://your-vercel-domain.vercel.app` | ✅ Yes |
| `FRONTEND_URL` | `https://your-vercel-domain.vercel.app` | ✅ Yes |
| `BACKEND_PUBLIC_URL` | `https://aegis-proctor-backend.onrender.com` | ✅ Yes |

---

## Automatic Deployments

Vercel automatically deploys:
- **Production:** Every push to `main` branch
- **Preview:** Every pull request and branch push

**To manually redeploy:**
1. Go to Vercel Dashboard → Your Project → Deployments
2. Click "..." on latest deployment
3. Click "Redeploy"

---

## Custom Domain (Optional)

After deployment, you can add a custom domain:

1. Go to Vercel Project Settings → Domains
2. Add your domain (e.g., `exams.youruniversity.edu`)
3. Update DNS records as instructed by Vercel
4. Update Render `CORS_ORIGINS` to include new domain

---

## Performance Optimization

Vercel provides:
- ✅ Global CDN (edge network)
- ✅ Automatic HTTPS/SSL
- ✅ HTTP/2 and compression
- ✅ Image optimization (if used)
- ✅ Automatic caching headers

**No additional configuration needed!**

---

## Deployment Checklist

Before deploying:
- [ ] Render backend is deployed and running
- [ ] Have Render backend URL ready
- [ ] Vercel account created
- [ ] GitHub repository accessible

During deployment:
- [ ] Set Root Directory to `frontend`
- [ ] Add `VITE_API_URL` environment variable
- [ ] Deploy and wait for completion

After deployment:
- [ ] Copy Vercel domain URL
- [ ] Update Render `CORS_ORIGINS`
- [ ] Update Render `FRONTEND_URL`
- [ ] Test login on Vercel domain
- [ ] Verify CSE BTech exam loads
- [ ] Check browser console for errors

---

## Summary

**What You Need:**
1. Render backend URL (from your Render dashboard)
2. Format: `https://your-service-name.onrender.com/api`

**Vercel Configuration:**
- Root Directory: `frontend`
- Environment Variable: `VITE_API_URL=https://your-backend.onrender.com/api`
- Framework: Vite (auto-detected)

**After Vercel Deploys:**
- Get Vercel domain from deployment
- Update Render backend CORS_ORIGINS with Vercel domain
- Test login and exam functionality

**Expected URLs:**
- Frontend: `https://smart-exam-proctoring.vercel.app` (or similar)
- Backend: `https://aegis-proctor-backend.onrender.com` (your actual name)
- API: `https://aegis-proctor-backend.onrender.com/api`

---

## Need Help?

**Documentation:**
- Vercel Docs: https://vercel.com/docs
- Vite Docs: https://vitejs.dev/guide/
- Repository: https://github.com/Amann2907/Smart-Exam-proctoring

**Common Issues:**
- CORS errors → Update backend CORS_ORIGINS
- 404 on refresh → Check vercel.json (already configured ✅)
- API errors → Verify VITE_API_URL and backend status
- Blank page → Check browser console and build logs

---

**Ready to deploy!** Follow the steps above to get your frontend live on Vercel.
