class BondError(ValueError):
    """Input or domain failure with a stable machine-readable code."""

    def __init__(self, code: str, message: str, field: str | None = None):
        super().__init__(message)
        self.code, self.message, self.field = code, message, field

    def to_dict(self) -> dict:
        return {"code": self.code, "field": self.field, "message": self.message}
