"""
Persistent Evidence Storage Adapter for AegisProctor 2.0.
Supports Cloudflare R2, Amazon S3 (private bucket + SigV4 presigned URLs),
Cloudinary (private/authenticated delivery), and local filesystem (dev only).
"""

import base64
import hashlib
import hmac
import json
import os
import time
import urllib.parse
import urllib.request
import uuid
from datetime import datetime, timedelta
from flask import current_app
from config import is_production_env


def _sha256_hex(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def _hmac_sha256(key: bytes, msg: str) -> bytes:
    return hmac.new(key, msg.encode('utf-8'), hashlib.sha256).digest()


def _resolve_s3_endpoint(provider: str, endpoint: str, bucket: str, region: str) -> str:
    if endpoint:
        return endpoint.rstrip('/')
    if provider == 's3':
        reg = region if region and region != 'auto' else 'us-east-1'
        return f"https://{bucket}.s3.{reg}.amazonaws.com"
    raise ValueError("STORAGE_ENDPOINT is required for Cloudflare R2.")


def _s3_signature_v4_headers(method: str, endpoint_url: str, bucket: str, object_key: str,
                             region: str, access_key: str, secret_key: str,
                             payload: bytes, content_type: str) -> tuple[str, dict]:
    """Compute AWS Signature Version 4 headers for S3 / Cloudflare R2 PUT or GET."""
    parsed = urllib.parse.urlparse(endpoint_url)
    host = parsed.netloc
    scheme = parsed.scheme or 'https'
    encoded_key = urllib.parse.quote(object_key.lstrip('/'), safe='/')
    canonical_uri = f"/{bucket}/{encoded_key}" if bucket and not host.startswith(f"{bucket}.") else f"/{encoded_key}"
    url = f"{scheme}://{host}{canonical_uri}"

    now = datetime.utcnow()
    amz_date = now.strftime('%Y%m%dT%H%M%SZ')
    date_stamp = now.strftime('%Y%m%d')
    payload_hash = _sha256_hex(payload)

    headers_to_sign = {
        'host': host,
        'x-amz-content-sha256': payload_hash,
        'x-amz-date': amz_date,
    }
    if content_type:
        headers_to_sign['content-type'] = content_type

    sorted_keys = sorted(headers_to_sign.keys())
    canonical_headers = ''.join(f"{k}:{headers_to_sign[k]}\n" for k in sorted_keys)
    signed_headers = ';'.join(sorted_keys)

    canonical_request = '\n'.join([
        method,
        canonical_uri,
        '',
        canonical_headers,
        signed_headers,
        payload_hash,
    ])
    credential_scope = f"{date_stamp}/{region}/s3/aws4_request"
    string_to_sign = '\n'.join([
        'AWS4-HMAC-SHA256',
        amz_date,
        credential_scope,
        hashlib.sha256(canonical_request.encode('utf-8')).hexdigest(),
    ])

    k_date = _hmac_sha256(f"AWS4{secret_key}".encode('utf-8'), date_stamp)
    k_region = _hmac_sha256(k_date, region)
    k_service = _hmac_sha256(k_region, 's3')
    k_signing = _hmac_sha256(k_service, 'aws4_request')
    signature = hmac.new(k_signing, string_to_sign.encode('utf-8'), hashlib.sha256).hexdigest()

    auth_header = (
        f"AWS4-HMAC-SHA256 Credential={access_key}/{credential_scope}, "
        f"SignedHeaders={signed_headers}, Signature={signature}"
    )

    out_headers = {
        'Authorization': auth_header,
        'x-amz-date': amz_date,
        'x-amz-content-sha256': payload_hash,
    }
    if content_type:
        out_headers['Content-Type'] = content_type
    return url, out_headers


def generate_s3_presigned_get_url(
    endpoint_url: str,
    bucket: str,
    object_key: str,
    region: str,
    access_key: str,
    secret_key: str,
    expires_in: int = 300,
) -> str:
    """Generate a time-limited AWS SigV4 presigned GET URL for private S3 / R2 objects."""
    parsed = urllib.parse.urlparse(endpoint_url)
    host = parsed.netloc
    scheme = parsed.scheme or 'https'
    encoded_key = urllib.parse.quote(object_key.lstrip('/'), safe='/')
    canonical_uri = f"/{bucket}/{encoded_key}" if bucket and not host.startswith(f"{bucket}.") else f"/{encoded_key}"

    now = datetime.utcnow()
    amz_date = now.strftime('%Y%m%dT%H%M%SZ')
    date_stamp = now.strftime('%Y%m%d')
    credential_scope = f"{date_stamp}/{region}/s3/aws4_request"

    query_params = {
        'X-Amz-Algorithm': 'AWS4-HMAC-SHA256',
        'X-Amz-Credential': f"{access_key}/{credential_scope}",
        'X-Amz-Date': amz_date,
        'X-Amz-Expires': str(int(expires_in)),
        'X-Amz-SignedHeaders': 'host',
    }
    canonical_qs = '&'.join(
        f"{urllib.parse.quote(k, safe='~')}={urllib.parse.quote(v, safe='~')}"
        for k, v in sorted(query_params.items())
    )
    canonical_request = '\n'.join([
        'GET',
        canonical_uri,
        canonical_qs,
        f"host:{host}\n",
        'host',
        'UNSIGNED-PAYLOAD',
    ])
    string_to_sign = '\n'.join([
        'AWS4-HMAC-SHA256',
        amz_date,
        credential_scope,
        hashlib.sha256(canonical_request.encode('utf-8')).hexdigest(),
    ])
    k_date = _hmac_sha256(f"AWS4{secret_key}".encode('utf-8'), date_stamp)
    k_region = _hmac_sha256(k_date, region)
    k_service = _hmac_sha256(k_region, 's3')
    k_signing = _hmac_sha256(k_service, 'aws4_request')
    signature = hmac.new(k_signing, string_to_sign.encode('utf-8'), hashlib.sha256).hexdigest()

    return f"{scheme}://{host}{canonical_uri}?{canonical_qs}&X-Amz-Signature={signature}"


class EvidenceStorageService:
    """Stores and retrieves violation screenshot evidence safely across providers."""

    @staticmethod
    def _validate_provider_creds(provider: str) -> dict:
        strict = is_production_env(current_app.config)
        if strict and provider == 'local':
            raise RuntimeError("Local evidence storage is disabled in production; configure r2, s3, or cloudinary.")

        if provider in ('s3', 'r2'):
            bucket = current_app.config.get('STORAGE_BUCKET', '').strip()
            region = (current_app.config.get('STORAGE_REGION') or ('auto' if provider == 'r2' else 'us-east-1')).strip()
            endpoint = _resolve_s3_endpoint(provider, current_app.config.get('STORAGE_ENDPOINT', ''), bucket, region)
            access_key = current_app.config.get('STORAGE_ACCESS_KEY', '').strip()
            secret_key = current_app.config.get('STORAGE_SECRET_KEY', '').strip()
            if not all([bucket, endpoint, access_key, secret_key]):
                raise RuntimeError(f"Missing required credentials for STORAGE_PROVIDER='{provider}'.")
            return {'bucket': bucket, 'region': region, 'endpoint': endpoint, 'access_key': access_key, 'secret_key': secret_key}

        if provider == 'cloudinary':
            cloud_name = current_app.config.get('STORAGE_BUCKET', '').strip()
            api_key = current_app.config.get('STORAGE_ACCESS_KEY', '').strip()
            api_secret = current_app.config.get('STORAGE_SECRET_KEY', '').strip()
            if not all([cloud_name, api_key, api_secret]):
                raise RuntimeError("Missing required credentials for STORAGE_PROVIDER='cloudinary'.")
            return {'cloud_name': cloud_name, 'api_key': api_key, 'api_secret': api_secret}

        if provider != 'local':
            raise RuntimeError(f"Unsupported STORAGE_PROVIDER '{provider}'.")
        return {}

    @staticmethod
    def save_evidence(image_bytes: bytes, college_id: int, exam_id: int,
                      attempt_id: int, violation_type: str, mime_type: str = 'image/jpeg') -> dict:
        provider = (current_app.config.get('STORAGE_PROVIDER') or 'local').lower()
        creds = EvidenceStorageService._validate_provider_creds(provider)
        ext = 'jpg' if 'jpeg' in mime_type or 'jpg' in mime_type else 'png'
        safe_type = ''.join(c for c in violation_type if c.isalnum() or c in ('_', '-'))[:40]
        object_key = f"college_{college_id}/exam_{exam_id}/attempt_{attempt_id}/{safe_type}_{uuid.uuid4().hex}.{ext}"
        checksum = _sha256_hex(image_bytes)
        retention_days = current_app.config.get('EVIDENCE_RETENTION_DAYS', 90)
        expires_at = datetime.utcnow() + timedelta(days=retention_days)

        if provider in ('s3', 'r2'):
            url, headers = _s3_signature_v4_headers(
                'PUT', creds['endpoint'], creds['bucket'], object_key, creds['region'],
                creds['access_key'], creds['secret_key'], image_bytes, mime_type,
            )
            req = urllib.request.Request(url, data=image_bytes, headers=headers, method='PUT')
            with urllib.request.urlopen(req, timeout=10) as resp:
                if resp.status not in (200, 201, 204):
                    raise RuntimeError(f"{provider.upper()} upload returned HTTP {resp.status}")
            return {
                'storage_provider': provider,
                'object_key': object_key,
                'mime_type': mime_type,
                'sha256_checksum': checksum,
                'file_size_bytes': len(image_bytes),
                'expires_at': expires_at,
            }

        if provider == 'cloudinary':
            timestamp = str(int(time.time()))
            public_id = object_key.rsplit('.', 1)[0]
            sig_params = f"public_id={public_id}&timestamp={timestamp}&type=authenticated{creds['api_secret']}"
            signature = hashlib.sha1(sig_params.encode('utf-8')).hexdigest()
            b64_data = f"data:{mime_type};base64,{base64.b64encode(image_bytes).decode('ascii')}"
            form_data = urllib.parse.urlencode({
                'file': b64_data,
                'public_id': public_id,
                'type': 'authenticated',
                'timestamp': timestamp,
                'api_key': creds['api_key'],
                'signature': signature,
            }).encode('utf-8')
            upload_url = f"https://api.cloudinary.com/v1_1/{creds['cloud_name']}/image/upload"
            req = urllib.request.Request(upload_url, data=form_data, method='POST')
            with urllib.request.urlopen(req, timeout=10) as resp:
                body = json.loads(resp.read().decode('utf-8'))
            return {
                'storage_provider': 'cloudinary',
                'object_key': f"{body.get('public_id', public_id)}.{body.get('format', ext)}",
                'mime_type': mime_type,
                'sha256_checksum': checksum,
                'file_size_bytes': len(image_bytes),
                'expires_at': expires_at,
            }

        # Local dev filesystem
        upload_root = os.path.abspath(current_app.config['UPLOAD_FOLDER'])
        target_path = os.path.abspath(os.path.join(upload_root, object_key))
        if not target_path.startswith(upload_root + os.sep):
            raise ValueError("Invalid evidence storage path")
        os.makedirs(os.path.dirname(target_path), exist_ok=True)
        with open(target_path, 'wb') as f:
            f.write(image_bytes)

        return {
            'storage_provider': 'local',
            'object_key': object_key,
            'mime_type': mime_type,
            'sha256_checksum': checksum,
            'file_size_bytes': len(image_bytes),
            'expires_at': expires_at,
        }

    @staticmethod
    def generate_signed_download_url(storage_provider: str, object_key: str, expires_in: int = 300) -> str | None:
        """Generate a signed cloud URL for private S3/R2 or authenticated Cloudinary delivery."""
        if storage_provider in ('s3', 'r2'):
            creds = EvidenceStorageService._validate_provider_creds(storage_provider)
            return generate_s3_presigned_get_url(
                endpoint_url=creds['endpoint'],
                bucket=creds['bucket'],
                object_key=object_key,
                region=creds['region'],
                access_key=creds['access_key'],
                secret_key=creds['secret_key'],
                expires_in=expires_in,
            )

        if storage_provider == 'cloudinary':
            creds = EvidenceStorageService._validate_provider_creds('cloudinary')
            to_sign = f"/{object_key}"
            digest = hashlib.sha256((to_sign + creds['api_secret']).encode('utf-8')).digest()
            sig = base64.urlsafe_b64encode(digest[:6]).decode('ascii')
            return f"https://res.cloudinary.com/{creds['cloud_name']}/image/authenticated/s--{sig}--/{object_key}"

        return None

    @staticmethod
    def fetch_evidence_bytes(storage_provider: str, object_key: str) -> bytes | None:
        """Retrieve raw evidence bytes safely for authenticated proxy delivery."""
        if storage_provider == 'local':
            upload_root = os.path.abspath(current_app.config['UPLOAD_FOLDER'])
            target_path = os.path.abspath(os.path.join(upload_root, object_key))
            if not target_path.startswith(upload_root + os.sep) or not os.path.isfile(target_path):
                return None
            with open(target_path, 'rb') as f:
                return f.read()

        if storage_provider in ('s3', 'r2'):
            creds = EvidenceStorageService._validate_provider_creds(storage_provider)
            url, headers = _s3_signature_v4_headers(
                'GET', creds['endpoint'], creds['bucket'], object_key, creds['region'],
                creds['access_key'], creds['secret_key'], b'', '',
            )
            req = urllib.request.Request(url, headers=headers, method='GET')
            with urllib.request.urlopen(req, timeout=10) as resp:
                return resp.read()

        if storage_provider == 'cloudinary':
            signed_url = EvidenceStorageService.generate_signed_download_url('cloudinary', object_key)
            if signed_url:
                with urllib.request.urlopen(signed_url, timeout=10) as resp:
                    return resp.read()

        return None
