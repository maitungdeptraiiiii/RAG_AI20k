"""Exception dùng chung cho toàn app."""


class AppError(Exception):
    """Lỗi có mã theo DATA-CONTRACT mục 6; API map `code` sang HTTP status."""

    code = "internal"


class RetrievalError(AppError):
    """Embedding/vector store lỗi sau khi đã retry (API trả 502)."""

    code = "retrieval_error"


class LLMError(AppError):
    """Gọi LLM lỗi sau khi đã retry, hoặc thiếu cấu hình LLM (API trả 502)."""

    code = "llm_error"
