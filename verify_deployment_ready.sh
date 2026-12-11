#!/bin/bash
# Deployment Readiness Verification Script for AegisProctor 2.0

echo "🔍 AegisProctor 2.0 Deployment Readiness Check"
echo "=============================================="
echo ""

ERRORS=0
WARNINGS=0

# Check if we're in the right directory
if [ ! -f "render.yaml" ]; then
    echo "❌ Error: render.yaml not found. Run this script from project root."
    exit 1
fi

echo "✅ Project root directory confirmed"

# Check Git repository
if [ -d ".git" ]; then
    echo "✅ Git repository initialized"
    
    # Check for uncommitted changes
    if [ -n "$(git status --porcelain)" ]; then
        echo "⚠️  Warning: Uncommitted changes detected"
        WARNINGS=$((WARNINGS + 1))
    else
        echo "✅ All changes committed"
    fi
    
    # Check for remote
    if git remote -v | grep -q "origin"; then
        REMOTE=$(git remote get-url origin)
        echo "✅ Git remote configured: $REMOTE"
    else
        echo "⚠️  Warning: No Git remote 'origin' configured"
        echo "   Run: git remote add origin https://github.com/YOUR-USERNAME/YOUR-REPO.git"
        WARNINGS=$((WARNINGS + 1))
    fi
else
    echo "❌ Error: Git repository not initialized"
    ERRORS=$((ERRORS + 1))
fi

echo ""
echo "📦 Checking Critical Files..."

# Check backend files
declare -a BACKEND_FILES=(
    "backend/app.py"
    "backend/requirements.txt"
    "backend/config.py"
    "backend/models.py"
    "backend/migrations_manager.py"
    "backend/.env.example"
)

for file in "${BACKEND_FILES[@]}"; do
    if [ -f "$file" ]; then
        echo "✅ $file"
    else
        echo "❌ Missing: $file"
        ERRORS=$((ERRORS + 1))
    fi
done

# Check frontend files
declare -a FRONTEND_FILES=(
    "frontend/package.json"
    "frontend/vite.config.js"
    "frontend/src/App.jsx"
    "frontend/src/main.jsx"
    "frontend/.env.example"
)

for file in "${FRONTEND_FILES[@]}"; do
    if [ -f "$file" ]; then
        echo "✅ $file"
    else
        echo "❌ Missing: $file"
        ERRORS=$((ERRORS + 1))
    fi
done

# Check deployment files
declare -a DEPLOY_FILES=(
    "render.yaml"
    "README.md"
    "DEPLOYMENT.md"
    ".gitignore"
)

for file in "${DEPLOY_FILES[@]}"; do
    if [ -f "$file" ]; then
        echo "✅ $file"
    else
        echo "❌ Missing: $file"
        ERRORS=$((ERRORS + 1))
    fi
done

echo ""
echo "🔒 Security Checks..."

# Check .gitignore
if grep -q "\.env" .gitignore; then
    echo "✅ .gitignore excludes .env files"
else
    echo "❌ .gitignore does not exclude .env files"
    ERRORS=$((ERRORS + 1))
fi

# Check if .env files are tracked
if git ls-files --error-unmatch backend/.env 2>/dev/null; then
    echo "❌ backend/.env is tracked in Git (SECURITY RISK!)"
    ERRORS=$((ERRORS + 1))
else
    echo "✅ backend/.env is not tracked in Git"
fi

if git ls-files --error-unmatch frontend/.env 2>/dev/null; then
    echo "❌ frontend/.env is tracked in Git (SECURITY RISK!)"
    ERRORS=$((ERRORS + 1))
else
    echo "✅ frontend/.env is not tracked in Git"
fi

# Check for database files
if git ls-files --error-unmatch "*.db" 2>/dev/null; then
    echo "❌ Database files (.db) are tracked in Git"
    ERRORS=$((ERRORS + 1))
else
    echo "✅ No database files tracked in Git"
fi

echo ""
echo "📋 Dependency Checks..."

# Check if psycopg2-binary is in requirements
if grep -q "psycopg2-binary" backend/requirements.txt; then
    echo "✅ PostgreSQL driver (psycopg2-binary) included"
else
    echo "⚠️  Warning: psycopg2-binary not found in requirements.txt"
    WARNINGS=$((WARNINGS + 1))
fi

# Check if gunicorn is in requirements
if grep -q "gunicorn" backend/requirements.txt; then
    echo "✅ Gunicorn WSGI server included"
else
    echo "❌ Gunicorn missing from requirements.txt"
    ERRORS=$((ERRORS + 1))
fi

# Check if opencv-python-headless is used (not opencv-python)
if grep -q "opencv-python-headless" backend/requirements.txt; then
    echo "✅ opencv-python-headless (headless) included"
elif grep -q "opencv-python" backend/requirements.txt; then
    echo "⚠️  Warning: opencv-python found (should use opencv-python-headless for Render)"
    WARNINGS=$((WARNINGS + 1))
fi

echo ""
echo "🎓 CSE BTech Examination Check..."

# Check if migration exists
if grep -q "_seed_cse_btech_examination" backend/migrations_manager.py; then
    echo "✅ CSE BTech examination migration found"
    
    # Count questions in migration
    QUESTION_COUNT=$(grep -c "question_text" backend/migrations_manager.py)
    if [ "$QUESTION_COUNT" -ge 50 ]; then
        echo "✅ At least 50 questions configured"
    else
        echo "⚠️  Warning: Only $QUESTION_COUNT questions found (expected 50)"
        WARNINGS=$((WARNINGS + 1))
    fi
else
    echo "❌ CSE BTech examination migration not found"
    ERRORS=$((ERRORS + 1))
fi

echo ""
echo "🎯 Render Configuration Check..."

# Check render.yaml structure
if grep -q "aegis-proctor-backend" render.yaml; then
    echo "✅ Backend service configured"
else
    echo "❌ Backend service not found in render.yaml"
    ERRORS=$((ERRORS + 1))
fi

if grep -q "aegis-proctor-frontend" render.yaml; then
    echo "✅ Frontend service configured"
else
    echo "❌ Frontend service not found in render.yaml"
    ERRORS=$((ERRORS + 1))
fi

if grep -q "startCommand.*gunicorn" render.yaml; then
    echo "✅ Gunicorn start command configured"
else
    echo "⚠️  Warning: Gunicorn start command not found in render.yaml"
    WARNINGS=$((WARNINGS + 1))
fi

if grep -q "healthCheckPath.*health" render.yaml; then
    echo "✅ Health check endpoint configured"
else
    echo "⚠️  Warning: Health check not configured"
    WARNINGS=$((WARNINGS + 1))
fi

echo ""
echo "=============================================="
echo "📊 Summary"
echo "=============================================="
echo "Errors: $ERRORS"
echo "Warnings: $WARNINGS"
echo ""

if [ $ERRORS -eq 0 ]; then
    echo "✨ Repository is ready for deployment!"
    echo ""
    echo "Next steps:"
    echo "1. Push to GitHub:"
    echo "   git remote add origin https://github.com/YOUR-USERNAME/YOUR-REPO.git"
    echo "   git push -u origin main"
    echo ""
    echo "2. Deploy to Render:"
    echo "   - Go to https://dashboard.render.com"
    echo "   - Click New → Blueprint"
    echo "   - Connect your GitHub repository"
    echo "   - Render will auto-detect render.yaml"
    echo ""
    echo "3. Configure environment variables (see RENDER_DEPLOYMENT_CHECKLIST.md)"
    echo ""
    exit 0
else
    echo "❌ Please fix $ERRORS error(s) before deploying"
    exit 1
fi
