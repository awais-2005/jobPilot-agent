class NotFoundError(Exception):
    def __init__(self, message: str) -> None:
        super().__init__(message)
        self.message = message


class ConflictError(Exception):
    def __init__(self, message: str) -> None:
        super().__init__(message)
        self.message = message


class ValidationError(Exception):
    def __init__(self, message: str) -> None:
        super().__init__(message)
        self.message = message


class AgentPausedError(Exception):
    def __init__(self, message: str) -> None:
        super().__init__(message)
        self.message = message


class AgentAlreadyRunningError(Exception):
    def __init__(self, message: str) -> None:
        super().__init__(message)
        self.message = message
