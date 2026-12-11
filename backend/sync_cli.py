"""Scheduled ERP Synchronization CLI Runner for Render Cron Jobs or local cron."""

import json
import sys
from app import create_app
from models import CollegeIntegration
from erp.sync_service import run_erp_sync


def main():
    app = create_app()
    with app.app_context():
        integrations = CollegeIntegration.query.filter_by(is_active=True, integration_mode='rest_api').all()
        summary = []
        for integration in integrations:
            logs = run_erp_sync(integration, triggered_by='scheduler')
            summary.append({'integration_id': integration.id, 'college_id': integration.college_id, 'logs': logs})
        print(json.dumps(summary, indent=2))
    return 0


if __name__ == '__main__':
    sys.exit(main())
