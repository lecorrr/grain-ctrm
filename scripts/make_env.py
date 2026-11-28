"""Create .env from .env.example with fresh secrets. Refuses to overwrite an existing .env."""

import secrets
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
GENERATED = {
    "DJANGO_SECRET_KEY": lambda: secrets.token_urlsafe(50),
    # Hex, so the password is safe inside a database URL and a Makefile.
    "POSTGRES_PASSWORD": lambda: secrets.token_hex(24),
    "GRAFANA_ADMIN_PASSWORD": lambda: secrets.token_urlsafe(18),
}


def main() -> int:
    target = ROOT / ".env"
    if target.exists():
        print(f"{target} already exists; delete it first to start over.", file=sys.stderr)
        return 1
    lines = []
    for line in (ROOT / ".env.example").read_text(encoding="utf-8").splitlines():
        key, sep, value = line.partition("=")
        if sep and key in GENERATED and not value:
            line = f"{key}={GENERATED[key]()}"
        lines.append(line)
    target.write_text("\n".join(lines) + "\n", encoding="utf-8")
    target.chmod(0o600)
    print(f"Wrote {target}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
