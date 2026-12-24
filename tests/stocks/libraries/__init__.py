from unittest.mock import MagicMock


def mock_response(status_code: int, payload) -> MagicMock:
    """
    Build an HTTP response with the given status and JSON payload.
    """
    response = MagicMock(status_code=status_code, ok=200 <= status_code < 300)
    response.json.return_value = payload
    return response
