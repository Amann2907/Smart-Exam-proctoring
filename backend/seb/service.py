"""
Safe Exam Browser (SEB) Configuration Generator & Cryptographic Verifier.
Implements official SEB Config Key / Browser Exam Key hash validation,
exam-specific .seb XML plist generation, sebs:// launch links, and quitURL handling.
"""

import base64
import hashlib
import hmac
import json
import plistlib
import urllib.parse


def strip_url_fragment(url: str) -> str:
    """Remove #fragment from an absolute URL as specified by SEB header hashing."""
    if not url:
        return ''
    parsed = urllib.parse.urlsplit(url)
    return urllib.parse.urlunsplit((parsed.scheme, parsed.netloc, parsed.path, parsed.query, ''))


def _canonicalize_seb_obj(obj):
    """
    Canonicalize a SEB plist dictionary following SEB Config Key specification:
    - Remove 'originatorVersion'
    - Remove empty dicts
    - Base64-encode <data> byte buffers
    - Sort keys case-insensitively alphabetically
    """
    if isinstance(obj, (bytes, bytearray)):
        return base64.b64encode(bytes(obj)).decode('ascii')
    if isinstance(obj, dict):
        cleaned = {}
        for k in sorted(obj.keys(), key=lambda s: s.lower()):
            if k == 'originatorVersion':
                continue
            val = _canonicalize_seb_obj(obj[k])
            if isinstance(val, dict) and len(val) == 0:
                continue
            cleaned[k] = val
        return cleaned
    if isinstance(obj, list):
        return [_canonicalize_seb_obj(item) for item in obj]
    return obj


def compute_seb_config_key(config_dict: dict) -> str:
    """Compute the SHA-256 Config Key (lowercase hex) for a SEB configuration dictionary."""
    canonical = _canonicalize_seb_obj(config_dict)
    serialized = json.dumps(canonical, separators=(',', ':'), ensure_ascii=False)
    return hashlib.sha256(serialized.encode('utf-8')).hexdigest()


def build_seb_config_dict(
    exam_id: int,
    exam_title: str,
    start_url: str,
    quit_url: str,
    allowed_domains: list[str] | None = None,
    quit_password_hash: str | None = None,
    allow_webcam: bool = True,
) -> dict:
    """
    Build an exam-specific SEB plist configuration dictionary enabling
    sendBrowserExamKey, kiosk lockdown, URL filtering, and WebRTC media permissions.
    """
    url_filters = []
    for domain in (allowed_domains or []):
        if domain:
            url_filters.append({
                'action': 1,  # allow
                'active': True,
                'expression': f"*{domain}*",
                'regex': False,
            })

    config = {
        'allowBrowsingBackForward': False,
        'allowDeveloperConsole': False,
        'allowDictionaryLookup': False,
        'allowDisplayMirroring': False,
        'allowDownUploads': False,
        'allowFind': False,
        'allowPDFPlugIn': False,
        'allowPreferencesWindow': False,
        'allowPrint': False,
        'allowQuit': True,
        'allowScreenSharing': False,
        'allowSpellCheck': False,
        'allowSwitchToApplications': False,
        'allowUserSwitching': False,
        'allowVideoCapture': bool(allow_webcam),
        'allowAudioCapture': bool(allow_webcam),
        'browserWindowAllowAddressBar': False,
        'browserWindowAllowReload': True,
        'browserWindowShowURL': 0,
        'createNewDesktop': True,
        'enableBrowserWindowToolbar': False,
        'enablePrintScreen': False,
        'enablePrivateClipboard': True,
        'enableURLFilter': bool(url_filters),
        'enableURLContentFilter': False,
        'examSessionClearCookiesOnEnd': True,
        'examSessionClearCookiesOnStart': True,
        'monitorProcesses': True,
        'newBrowserWindowByLinkPolicy': 0,
        'newBrowserWindowByScriptPolicy': 0,
        'quitURL': quit_url,
        'quitURLConfirm': False,
        'quitURLRestart': False,
        'restartExamUseStartURL': True,
        'sendBrowserExamKey': True,
        'showMenuBar': False,
        'showReloadButton': True,
        'showTaskBar': True,
        'showTime': True,
        'startURL': start_url,
        'startURLAllowDeepLink': True,
        'URLFilterRules': url_filters,
        'examKeySalt': hashlib.sha256(f"aegis-{exam_id}-{exam_title}".encode('utf-8')).digest(),
    }

    if quit_password_hash:
        config['hashedQuitPassword'] = quit_password_hash

    return config


def render_seb_plist_bytes(config_dict: dict) -> bytes:
    """Serialize SEB configuration dictionary to XML .seb plist bytes."""
    return plistlib.dumps(config_dict, fmt=plistlib.FMT_XML, sort_keys=True)


def build_sebs_launch_url(config_download_url: str) -> str:
    """Convert an https:// config download URL to an sebs:// deep link."""
    if config_download_url.startswith('https://'):
        return 'sebs://' + config_download_url[len('https://'):]
    if config_download_url.startswith('http://'):
        return 'seb://' + config_download_url[len('http://'):]
    return config_download_url


def detect_client_os(user_agent: str) -> dict:
    """Inspect User-Agent purely for OS compatibility advisory (never for security trust)."""
    ua = (user_agent or '').lower()
    if 'windows' in ua:
        return {'os': 'Windows', 'seb_supported': True}
    if 'macintosh' in ua or 'mac os x' in ua:
        return {'os': 'macOS', 'seb_supported': True}
    if 'ipad' in ua or 'iphone' in ua:
        return {'os': 'iOS/iPadOS', 'seb_supported': True}
    if 'cros' in ua:
        return {'os': 'ChromeOS', 'seb_supported': False}
    if 'linux' in ua:
        return {'os': 'Linux', 'seb_supported': False}
    return {'os': 'Unknown', 'seb_supported': False}


def verify_seb_request(
    headers: dict,
    candidate_urls: list[str],
    expected_config_key: str | None,
    allowed_bek_keys: list[str] | None = None,
) -> dict:
    """
    Cryptographically verify incoming SEB HTTP headers:
    - X-SafeExamBrowser-ConfigKeyHash = SHA256(normalized_url + expected_config_key)
    - X-SafeExamBrowser-RequestHash = SHA256(normalized_url + browser_exam_key) (if BEK list configured)
    Supports checking multiple candidate URLs (e.g. direct API URL and proxied frontend URL).
    """
    norm_headers = {k.lower(): v for k, v in headers.items()}
    ck_hash_header = (norm_headers.get('x-safeexambrowser-configkeyhash') or '').strip().lower()
    req_hash_header = (norm_headers.get('x-safeexambrowser-requesthash') or '').strip().lower()

    if not ck_hash_header and not req_hash_header:
        return {
            'verified': False,
            'reason': 'Missing Safe Exam Browser cryptographic headers (X-SafeExamBrowser-ConfigKeyHash).',
            'matched_url': None,
        }

    cleaned_urls = []
    for u in candidate_urls:
        stripped = strip_url_fragment(u)
        if stripped and stripped not in cleaned_urls:
            cleaned_urls.append(stripped)

    if expected_config_key and ck_hash_header:
        ck_lower = expected_config_key.strip().lower()
        for url in cleaned_urls:
            expected_digest = hashlib.sha256(f"{url}{ck_lower}".encode('utf-8')).hexdigest()
            if hmac.compare_digest(ck_hash_header, expected_digest):
                return {
                    'verified': True,
                    'method': 'config_key_hash',
                    'config_key_hash': ck_hash_header,
                    'matched_url': url,
                }

    if allowed_bek_keys and req_hash_header:
        for bek in allowed_bek_keys:
            bek_lower = bek.strip().lower()
            for url in cleaned_urls:
                expected_digest = hashlib.sha256(f"{url}{bek_lower}".encode('utf-8')).hexdigest()
                if hmac.compare_digest(req_hash_header, expected_digest):
                    return {
                        'verified': True,
                        'method': 'browser_exam_key_hash',
                        'config_key_hash': ck_hash_header or req_hash_header,
                        'matched_url': url,
                    }

    return {
        'verified': False,
        'reason': 'Safe Exam Browser ConfigKeyHash / RequestHash verification failed.',
        'matched_url': None,
    }
