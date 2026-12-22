"""Verified HTTPS transport using curl's native certificate trust store.

Small range responses are staged in a temporary file; all certificate checks
remain enabled. The response interface is compatible with HTTPClient.open and
the bounded, identity-checked downloader in mexico_range_download.py.
"""
from __future__ import annotations

from email.parser import Parser
from pathlib import Path
import re
import shutil
import subprocess
import tempfile
from urllib.parse import urlsplit

from download_chile_sources import Probe, USER_AGENT, _normalise_url


class CurlResponse:
    def __init__(self, url: str, *, headers: dict[str, str] | None = None,
                 timeout: int = 120, head: bool = False):
        if urlsplit(url).scheme != 'https':
            raise ValueError('Curl transport accepts HTTPS only')
        executable = shutil.which('curl')
        if not executable:
            raise RuntimeError('curl is required for the native HTTPS transport')
        self._temporary = tempfile.TemporaryDirectory(prefix='autism-https-')
        self._stream = None
        directory = Path(self._temporary.name)
        header_path, body_path = directory / 'headers.txt', directory / 'body.bin'
        command = [executable, '--silent', '--show-error', '--fail', '--location',
                   '--proto', '=https', '--proto-redir', '=https',
                   '--connect-timeout', str(min(timeout, 30)), '--max-time', str(timeout),
                   '--user-agent', USER_AGENT, '--header', 'Accept-Encoding: identity',
                   '--dump-header', str(header_path), '--output', str(body_path),
                   '--write-out', '%{http_code}\n%{url_effective}\n']
        if head:
            command.append('--head')
        for key, value in (headers or {}).items():
            if any(c in str(key) + str(value) for c in '\r\n'):
                self.close()
                raise ValueError('Invalid HTTP header')
            command.extend(['--header', f'{key}: {value}'])
        command.append(_normalise_url(url))
        try:
            completed = subprocess.run(command, capture_output=True, text=True,
                                       timeout=timeout + 15, check=False)
            if completed.returncode:
                raise OSError(f'curl failed ({completed.returncode}): {completed.stderr.strip()[:500]}')
            details = completed.stdout.splitlines()
            if len(details) != 2 or not details[0].isdigit():
                raise OSError('Unexpected curl response metadata')
            self.status, self._url = int(details[0]), details[1]
            if urlsplit(self._url).scheme != 'https' or self.status not in (200, 206):
                raise OSError(f'Unexpected HTTPS response: {self.status}')
            raw_headers = header_path.read_text(encoding='iso-8859-1')
            blocks = re.split(r'(?m)(?=^HTTP/\S+\s+\d{3})', raw_headers)
            blocks = [block for block in blocks if block.startswith('HTTP/')]
            if not blocks:
                raise OSError('HTTP response headers are missing')
            last = blocks[-1].splitlines()
            if int(last[0].split()[1]) != self.status:
                raise OSError('HTTP header status differs from final curl status')
            self.headers = Parser().parsestr('\n'.join(last[1:]))
            if not head and self.headers.get('Content-Length'):
                if int(self.headers['Content-Length']) != body_path.stat().st_size:
                    raise OSError('HTTP body length differs from Content-Length')
            self._stream = body_path.open('rb')
        except BaseException:
            self.close()
            raise

    def read(self, size: int = -1) -> bytes:
        return self._stream.read(size)

    def geturl(self) -> str:
        return self._url

    def getcode(self) -> int:
        return self.status

    def close(self) -> None:
        if self._stream is not None:
            self._stream.close()
            self._stream = None
        self._temporary.cleanup()

    def __enter__(self):
        return self

    def __exit__(self, exc_type, exc_value, traceback):
        self.close()


class CurlHTTPSClient:
    def open(self, url: str, headers: dict[str, str] | None = None, timeout: int = 120):
        return CurlResponse(url, headers=headers, timeout=timeout)

    def probe(self, url: str) -> Probe:
        with CurlResponse(url, timeout=90, head=True) as response:
            size = response.headers.get('Content-Length', '')
            if not size.isdigit() or int(size) <= 0:
                raise OSError('Server did not provide a positive Content-Length')
            return Probe(size=int(size), resolved_url=response.geturl(),
                         etag=response.headers.get('ETag', ''),
                         last_modified=response.headers.get('Last-Modified', ''))
