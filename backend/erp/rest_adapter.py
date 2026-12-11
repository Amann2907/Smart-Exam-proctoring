"""
Configurable Vendor-Independent REST API ERP Adapter.
Uses endpoint paths, auth headers, pagination keys, and field mappings
configured per college in `college_integrations.field_mapping_json`.
Never hardcodes or invents vendor-specific ERP URLs.
"""

import base64
import json
import urllib.parse
import urllib.request
from .base import BaseERPAdapter


def _extract_path(obj: dict, path: str, default=None):
    """Extract nested dict values via dot-separated path (e.g. 'department.code')."""
    if not path:
        return default
    curr = obj
    for part in path.split('.'):
        if isinstance(curr, dict) and part in curr:
            curr = curr[part]
        else:
            return default
    return curr


class RESTERPAdapter(BaseERPAdapter):
    """Generic REST adapter driven completely by institution configuration."""

    def _build_headers(self) -> dict:
        headers = {'Accept': 'application/json', 'User-Agent': 'AegisProctor-ERP-Sync/2.0'}
        auth_type = (self.integration.auth_type or 'bearer').lower()

        if auth_type == 'bearer' and self.credentials.get('token'):
            headers['Authorization'] = f"Bearer {self.credentials['token']}"
        elif auth_type == 'api_key' and self.credentials.get('api_key'):
            header_name = self.credentials.get('api_key_header') or 'X-API-Key'
            headers[header_name] = self.credentials['api_key']
        elif auth_type == 'basic' and self.credentials.get('username'):
            raw = f"{self.credentials['username']}:{self.credentials.get('password', '')}".encode('utf-8')
            headers['Authorization'] = f"Basic {base64.b64encode(raw).decode('ascii')}"
        elif auth_type == 'oauth2_client_credentials' and self.credentials.get('token_url'):
            token = self._fetch_client_credentials_token()
            if token:
                headers['Authorization'] = f"Bearer {token}"
        return headers

    def _fetch_client_credentials_token(self) -> str | None:
        token_url = self.credentials.get('token_url')
        client_id = self.credentials.get('client_id')
        client_secret = self.credentials.get('client_secret')
        if not all([token_url, client_id, client_secret]):
            return None
        payload = urllib.parse.urlencode({
            'grant_type': 'client_credentials',
            'client_id': client_id,
            'client_secret': client_secret,
            'scope': self.credentials.get('scope', ''),
        }).encode('utf-8')
        req = urllib.request.Request(token_url, data=payload, method='POST')
        with urllib.request.urlopen(req, timeout=15) as resp:
            data = json.loads(resp.read().decode('utf-8'))
            return data.get('access_token')

    def _request_json(self, path: str, params: dict | None = None) -> dict | list:
        base_url = (self.integration.base_url or '').rstrip('/')
        if not base_url:
            raise ValueError("Integration base_url is not configured")
        if not path:
            raise ValueError("ERP endpoint path is not configured in field_mapping.endpoints")
        rel = path if path.startswith('/') else f"/{path}"
        url = f"{base_url}{rel}"
        if params:
            clean_params = {k: v for k, v in params.items() if v is not None}
            if clean_params:
                url = f"{url}?{urllib.parse.urlencode(clean_params)}"
        req = urllib.request.Request(url, headers=self._build_headers(), method='GET')
        with urllib.request.urlopen(req, timeout=20) as resp:
            return json.loads(resp.read().decode('utf-8'))

    def _fetch_paginated(self, endpoint_key: str, updated_since: str | None = None) -> list[dict]:
        endpoints = self.field_mapping.get('endpoints', {})
        path = endpoints.get(endpoint_key)
        if not path:
            return []

        pagination = self.field_mapping.get('pagination', {})
        data_key = pagination.get('data_key', 'data')
        page_param = pagination.get('page_param', 'page')
        limit_param = pagination.get('limit_param', 'limit')
        page_size = int(pagination.get('page_size', 100))
        since_param = pagination.get('updated_since_param', 'updated_since')
        max_pages = int(pagination.get('max_pages', 50))

        all_items = []
        for page in range(1, max_pages + 1):
            params = {page_param: page, limit_param: page_size}
            if updated_since:
                params[since_param] = updated_since
            payload = self._request_json(path, params=params)
            if isinstance(payload, list):
                items = payload
            elif isinstance(payload, dict):
                items = _extract_path(payload, data_key, [])
                if not isinstance(items, list):
                    items = []
            else:
                items = []

            all_items.extend(items)
            if len(items) < page_size or isinstance(payload, list):
                break
        return all_items

    def _map_records(self, raw_items: list[dict], entity_key: str, defaults: dict) -> list[dict]:
        entity_map = self.field_mapping.get('fields', {}).get(entity_key, {})
        mapped = []
        for item in raw_items:
            row = {}
            for canonical_field, default_source in defaults.items():
                source_path = entity_map.get(canonical_field, default_source)
                row[canonical_field] = _extract_path(item, source_path)
            mapped.append(row)
        return mapped

    def test_connection(self) -> dict:
        health_path = self.field_mapping.get('endpoints', {}).get('health')
        if not health_path:
            return {'ok': False, 'message': 'No health endpoint path configured in field_mapping.endpoints.health'}
        try:
            self._request_json(health_path)
            return {'ok': True, 'message': 'ERP REST endpoint responded successfully'}
        except Exception as e:
            return {'ok': False, 'message': f'ERP connection failed: {str(e)}'}

    def fetch_departments(self, updated_since: str | None = None) -> list[dict]:
        raw = self._fetch_paginated('departments', updated_since)
        return self._map_records(raw, 'departments', {
            'external_erp_id': 'id',
            'code': 'code',
            'name': 'name',
        })

    def fetch_courses(self, updated_since: str | None = None) -> list[dict]:
        raw = self._fetch_paginated('courses', updated_since)
        return self._map_records(raw, 'courses', {
            'external_erp_id': 'id',
            'code': 'code',
            'name': 'name',
            'department_code': 'department_code',
            'semester': 'semester',
            'credits': 'credits',
        })

    def fetch_students(self, updated_since: str | None = None) -> list[dict]:
        raw = self._fetch_paginated('students', updated_since)
        return self._map_records(raw, 'students', {
            'external_erp_id': 'id',
            'roll_number': 'roll_number',
            'registration_no': 'registration_no',
            'name': 'name',
            'email': 'email',
            'department_code': 'department_code',
            'semester': 'semester',
            'batch_year': 'batch_year',
            'status': 'status',
        })

    def fetch_examinations(self, updated_since: str | None = None) -> list[dict]:
        raw = self._fetch_paginated('examinations', updated_since)
        return self._map_records(raw, 'examinations', {
            'external_erp_exam_id': 'id',
            'title': 'title',
            'description': 'description',
            'course_code': 'course_code',
            'department_code': 'department_code',
            'duration_minutes': 'duration_minutes',
            'start_time': 'start_time',
            'end_time': 'end_time',
        })
