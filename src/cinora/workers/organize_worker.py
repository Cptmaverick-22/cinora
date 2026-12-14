"""Background worker for executing an organisation plan with journal tracking."""
from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path

from cinora.database.connection import connect
from cinora.database.repositories import OperationMode, OperationStatus
from cinora.services.history_manager import HistoryManager
from cinora.services.organizer import ExecutionReport, OrganizePlan, execute_plan
from cinora.workers.base import Worker


@dataclass(frozen=True)
class OrganizeOutcome:
    report: ExecutionReport
    operation_status: OperationStatus | None
    dry_run: bool


class OrganizeWorker(Worker):
    """Executes ``plan`` on a background thread using a thread-local DB connection."""

    def __init__(
        self,
        db_path: Path,
        plan: OrganizePlan,
        *,
        dry_run: bool = False,
        verify_hash: bool = True,
    ) -> None:
        super().__init__()
        self._db_path = db_path
        self._plan = plan
        self._dry_run = dry_run
        self._verify_hash = verify_hash

    def work(self) -> OrganizeOutcome:
        def on_progress(index: int, total: int, result) -> None:
            self.report_progress(index, total, f"{result.source.name}: {result.status.value.lower()}")

        if self._dry_run:
            report = execute_plan(
                self._plan,
                dry_run=True,
                cancel=self.is_cancelled,
                progress=on_progress,
            )
            return OrganizeOutcome(report=report, operation_status=None, dry_run=True)

        conn = connect(self._db_path)
        try:
            history = HistoryManager(conn)
            session = history.begin_session(OperationMode.MANUAL)
            report = execute_plan(
                self._plan,
                verify_hash=self._verify_hash,
                observer=session.observer,
                cancel=self.is_cancelled,
                progress=on_progress,
            )
            op_status = history.finish_session(session, report)
            return OrganizeOutcome(report=report, operation_status=op_status, dry_run=False)
        finally:
            conn.close()
