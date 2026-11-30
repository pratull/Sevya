from typing import Optional

from sqlalchemy.orm import Session

from app.modules.bookings.models import Booking
from app.modules.employee_applications.models import EmployeeApplication
from app.modules.employees.models import Employee
from app.modules.storage.models import FileObject


class FileObjectRepository:
    def __init__(self, db: Session):
        self.db = db

    def get_by_id(self, file_id: str) -> Optional[FileObject]:
        return self.db.get(FileObject, file_id)

    def get_booking(self, booking_id: str) -> Optional[Booking]:
        return self.db.get(Booking, booking_id)

    def get_employee(self, employee_id: str) -> Optional[Employee]:
        return self.db.get(Employee, employee_id)

    def get_application(self, application_id: str) -> Optional[EmployeeApplication]:
        return self.db.get(EmployeeApplication, application_id)

    def create(self, **fields) -> FileObject:
        obj = FileObject(**fields)
        self.db.add(obj)
        self.db.flush()
        return obj

    def commit(self) -> None:
        self.db.commit()

    def rollback(self) -> None:
        self.db.rollback()

    def refresh(self, instance: FileObject) -> None:
        self.db.refresh(instance)
