"""Internal reuse rights assertions. Source access and factual review are separate."""
from datetime import datetime, timezone
from urllib.parse import urlparse

LICENSES = {'CC0-1.0', 'CC-BY-4.0', 'CC-BY-SA-4.0', 'MIT', 'Apache-2.0'}


def validate(value, approved=False):
    # Frozen authored catalogs predate this field; absent means original authored text.
    if value is None:
        return
    if not isinstance(value, dict) or value.get('origin') not in ('original', 'third_party', 'synthetic'):
        raise ValueError('Invalid content provenance')
    if value['origin'] != 'third_party':
        if set(value) != {'origin'}:
            raise ValueError('Original provenance needs only origin')
        return
    required = {'origin', 'source_url', 'license', 'license_url', 'attribution', 'verified_by',
                'verified_at', 'evidence', 'content_accessible'}
    if set(value) != required:
        raise ValueError('Third-party content requires complete rights/provenance')
    for key in required - {'content_accessible'}:
        if not isinstance(value[key], str) or not value[key].strip():
            raise ValueError('Missing rights evidence: ' + key)
    if value['license'] not in LICENSES or value['content_accessible'] is not True:
        raise ValueError('Accessible content and verified public reuse license required')
    for key in ('source_url', 'license_url'):
        url = urlparse(value[key])
        if url.scheme != 'https' or not url.netloc:
            raise ValueError('Invalid rights URL')
    checked = datetime.fromisoformat(value['verified_at'])
    if checked.tzinfo is None or checked > datetime.now(timezone.utc) or len(value['evidence'].strip()) < 30:
        raise ValueError('Specific rights verification and nonfuture timestamp required')
