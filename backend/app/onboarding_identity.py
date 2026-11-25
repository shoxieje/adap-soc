"""Postgres inputs for onboarding checks #8 and #10."""

import uuid
from collections.abc import Mapping
from datetime import timedelta

from sqlalchemy import func, text
from sqlmodel import Session, col, select

from app.models import CardField, OnboardingSession
from ekyc.storage.fields import FieldCipher, id_number_hash

_SCREENING_FIELDS = frozenset({"full_name", "dob", "id_number", "sex", "expiry_date"})


class SqlOnboardingIdentity:
    """Work in the locked onboarding row's transaction. Never commit here."""

    def __init__(
        self, session: Session, current: OnboardingSession, *, key: str
    ) -> None:
        self.session = session
        self.current = current
        self.key = key
        self._staged: tuple[str, dict[str, str], dict[str, float]] | None = None

    def save(
        self,
        *,
        case_id: str,
        capture_id: str,
        fields: Mapping[str, str],
        confidences: Mapping[str, float],
    ) -> None:
        """Stage extracted OCR fields until `SqlCheckRunRecorder` flushes the OCR CheckRun."""
        if case_id != self.current.case_id:
            return
        self._staged = (capture_id, dict(fields), dict(confidences))

    def persist_staged(self, check_run_id: uuid.UUID) -> None:
        """Encrypt and insert staged OCR fields into `cardfield` without committing."""
        if self._staged is None:
            return
        capture_id, fields, confidences = self._staged
        self._staged = None
        cipher = FieldCipher(self.key)
        for field_name, raw_value in fields.items():
            if not raw_value:
                continue
            self.session.add(
                CardField(
                    case_id=self.current.case_id,
                    owner_id=self.current.owner_id,
                    capture_id=capture_id,
                    check_run_id=check_run_id,
                    field=field_name[:32],
                    ocr_value=cipher.encrypt(
                        raw_value,
                        check_run_id=check_run_id,
                        field=field_name[:32],
                        column="ocr",
                    ),
                    ocr_confidence=float(confidences.get(field_name, 0.0)),
                )
            )
        self.session.flush()

    def _latest_field_rows(self) -> list[CardField]:
        capture_id = self.current.front_capture_id
        if capture_id is None:
            return []
        scope = (
            CardField.case_id == self.current.case_id,
            CardField.owner_id == self.current.owner_id,
            CardField.capture_id == capture_id,
        )
        latest_run = self.session.exec(
            select(CardField.check_run_id)
            .where(*scope)
            .order_by(col(CardField.created_at).desc(), col(CardField.id).desc())
            .limit(1)
        ).first()
        if latest_run is None:
            return []
        return list(
            self.session.exec(
                select(CardField).where(*scope, CardField.check_run_id == latest_run)
            ).all()
        )

    def read_fields(self) -> dict[str, str]:
        """Use the latest encrypted OCR field set for this case's current card front."""
        rows = self._latest_field_rows()
        if not rows:
            return {}
        cipher = FieldCipher(self.key)
        try:
            return {
                row.field: cipher.decrypt(
                    row.ocr_value,
                    check_run_id=row.check_run_id,
                    field=row.field,
                    column="ocr",
                )
                for row in rows
                if row.field in _SCREENING_FIELDS
            }
        except ValueError:
            return {}

    def read_field_pairs(self) -> dict[str, tuple[str, str | None]]:
        """Decrypt every field of the latest OCR run as `(ocr_value, corrected_value)`."""
        rows = self._latest_field_rows()
        if not rows:
            return {}
        cipher = FieldCipher(self.key)
        try:
            return {
                row.field: (
                    cipher.decrypt(
                        row.ocr_value,
                        check_run_id=row.check_run_id,
                        field=row.field,
                        column="ocr",
                    ),
                    cipher.decrypt(
                        row.corrected_value,
                        check_run_id=row.check_run_id,
                        field=row.field,
                        column="corrected",
                    )
                    if row.corrected_value is not None
                    else None,
                )
                for row in rows
            }
        except ValueError:
            return {}

    def count_attempts(self, id_number: str) -> int:
        if self.current.submitted_at is None:
            raise ValueError("submitted onboarding session required")
        digest = id_number_hash(self.key, id_number)
        # Serialize simultaneous onboarding transactions for the same digest inside
        # the caller's transaction.
        lock_id = int.from_bytes(bytes.fromhex(digest[:16]), "big", signed=True)
        self.session.connection().execute(
            text("SELECT pg_advisory_xact_lock(:lock_id)").bindparams(lock_id=lock_id)
        )
        self.current.id_number_hash = digest
        self.session.add(self.current)
        self.session.flush()
        end = self.current.submitted_at
        prior = self.session.exec(
            select(func.count())
            .select_from(OnboardingSession)
            .where(
                OnboardingSession.id_number_hash == digest,
                OnboardingSession.case_id != self.current.case_id,
                col(OnboardingSession.submitted_at) > end - timedelta(hours=24),
            )
        ).one()
        return int(prior) + 1
