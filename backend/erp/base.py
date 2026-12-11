"""Abstract base adapter defining the vendor-independent ERP contract."""

from abc import ABC, abstractmethod


class BaseERPAdapter(ABC):
    """Contract implemented by REST, CSV/Excel, or future vendor-specific ERP adapters."""

    def __init__(self, integration, credentials: dict):
        self.integration = integration
        self.credentials = credentials or {}
        self.field_mapping = integration.field_mapping if integration else {}

    @abstractmethod
    def test_connection(self) -> dict:
        """Verify ERP connectivity and return {'ok': bool, 'message': str}."""

    @abstractmethod
    def fetch_departments(self, updated_since: str | None = None) -> list[dict]:
        """Return normalized department records: [{external_erp_id, code, name}]."""

    @abstractmethod
    def fetch_courses(self, updated_since: str | None = None) -> list[dict]:
        """Return normalized course records: [{external_erp_id, code, name, department_code, semester, credits}]."""

    @abstractmethod
    def fetch_students(self, updated_since: str | None = None) -> list[dict]:
        """Return normalized student records: [{external_erp_id, roll_number, registration_no, name, email, department_code, semester, batch_year, status}]."""

    @abstractmethod
    def fetch_examinations(self, updated_since: str | None = None) -> list[dict]:
        """Return normalized exam records if ERP exposes schedules."""
