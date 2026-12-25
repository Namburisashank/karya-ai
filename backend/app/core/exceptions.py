
class KaryaError(Exception):

    def __init__(
        self,
        message: str,
        code: str = "INTERNAL_ERROR",
        status_code: int = 500,
        retryable: bool = False,
    ):

        super().__init__(message)

        self.message = message
        self.code = code
        self.status_code = status_code
        self.retryable = retryable


class SarvamServiceError(KaryaError):

    def __init__(
        self,
        message: str,
        code: str = "SARVAM_SERVICE_ERROR",
        status_code: int = 502,
        retryable: bool = False,
    ):

        super().__init__(
            message=message,
            code=code,
            status_code=status_code,
            retryable=retryable,
        )


class SarvamResponseError(SarvamServiceError):

    def __init__(
        self,
        message: str = (
            "The AI provider returned an invalid response."
        ),
    ):

        super().__init__(
            message=message,
            code="SARVAM_INVALID_RESPONSE",
            status_code=502,
            retryable=False,
        )
