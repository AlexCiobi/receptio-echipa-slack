"""Python-ul instalat de pe python.org nu vede certificatele sistemului; certifi le aduce.

Se importă primul, înainte de orice conexiune HTTPS (Slack, aiohttp).
"""

import os

import certifi

os.environ.setdefault("SSL_CERT_FILE", certifi.where())
