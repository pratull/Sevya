class StorageError(Exception):
    """Base exception for object storage failures."""


class StorageUnavailableError(StorageError):
    """Raised when MinIO cannot be reached or credentials fail."""


class StorageObjectNotFoundError(StorageError):
    """Raised when the requested object does not exist in MinIO."""


class InvalidFileError(StorageError):
    """Raised when an uploaded file fails validation."""

    def __init__(self, message: str, status_code: int = 400):
        super().__init__(message)
        self.status_code = status_code
