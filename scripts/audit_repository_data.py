from pathlib import Path
from collections import Counter
from urllib.parse import urlparse
import re

files = [
    Path("data/confluence/chunks.json"),
    Path("data/confluence/documents.json"),
    Path("data/monday/monday_export.json"),
]

credential_pattern = re.compile(
    r"api[_-]?key|api[_-]?token|access[_-]?token|password|secret",
    re.IGNORECASE,
)

url_pattern = re.compile(r"https?://[^\s\"']+")

for path in files:
    print(f"\nArchivo: {path}")

    if not path.exists():
        print("  No encontrado")
        continue

    content = path.read_text(encoding="utf-8")

    credential_matches = credential_pattern.findall(content)

    print("  Terminos relacionados con credenciales:")
    for term, count in Counter(
        match.lower() for match in credential_matches
    ).items():
        print(f"    {term}: {count}")

    urls = url_pattern.findall(content)

    hosts = Counter()

    for url in urls:
        host = urlparse(url).hostname
        if host:
            hosts[host] += 1

    print("  Dominios encontrados:")

    for host, count in hosts.items():
        print(f"    {host}: {count}")