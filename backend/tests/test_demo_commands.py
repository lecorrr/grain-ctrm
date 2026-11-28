"""The demo and benchmark commands run end to end on small data, so they do not rot."""

from datetime import date
from io import StringIO
from pathlib import Path

import pytest
from django.core.management import CommandError, call_command

from grain_ctrm.risk.models import PositionSnapshot
from grain_ctrm.trading.models import Contract, Delivery
from grain_ctrm.trading.tasks import reconcile_delivered_quantities

pytestmark = pytest.mark.django_db(transaction=True)


def test_seed_demo_builds_a_consistent_desk() -> None:
    out = StringIO()

    call_command(
        "seed_demo", "--password", "demo-password-2026", "--as-of", "2026-11-27", stdout=out
    )

    assert "password: demo-password-2026" in out.getvalue()
    assert Contract.objects.filter(status="confirmed").exists()
    assert Delivery.objects.exists()
    assert PositionSnapshot.objects.filter(as_of=date(2026, 11, 27)).exists()
    assert reconcile_delivered_quantities() == 0


def test_seed_volume_then_perf_report(tmp_path: Path) -> None:
    call_command("seed_volume", "--contracts", "300", stdout=StringIO())
    out = StringIO()

    call_command("perf_report", "--runs", "1", "--plans-dir", str(tmp_path), stdout=out)

    assert Contract.objects.count() == 300
    assert reconcile_delivered_quantities() == 0
    assert "| Open positions, all books | as built |" in out.getvalue()
    assert (tmp_path / "positions--as-built.txt").read_text().count("Execution Time") == 1


def test_seed_volume_refuses_a_database_with_contracts() -> None:
    call_command("seed_volume", "--contracts", "5", stdout=StringIO())

    with pytest.raises(CommandError, match="already has contracts"):
        call_command("seed_volume", "--contracts", "5", stdout=StringIO())
