"""Optional real agent chat over the validated OCR trial; BM25, no vector/VLM calls."""

from fastapi import HTTPException, Request
from fastapi.responses import FileResponse, JSONResponse

from src.api.agent_service import AgentChatService
from src.api.schemas import AgentChatRequest, AgentChatResponse
from src.core.errors import AppError, LLMError
from src.ingestion.ocr.contract import sha256
from src.retrieval.filters import same_model
from src.storage.repositories.tool_data import ToolDataStore
from src.tools.catalog import read_catalog


class TrialLive:
    """Adapt the existing agent's fixed retrieval slot, keeping hits labelled BM25."""

    def __init__(self, documents, retriever):
        self.documents = documents
        self.retriever = retriever

    def __getitem__(self, method):
        if method != "hybrid_rrf":
            raise KeyError(method)
        return self.retriever


def enable_trial_chat(app, store, settings):
    manifest = app.state.trial_manifest
    documents = app.state.trial_documents
    retriever = app.state.trial_services.retrievers["bm25"]
    settings = settings.model_copy(update={"chunk_config_hash": manifest["chunk_config_hash"]})
    traces = ToolDataStore(store.sessions)

    def record(trace_id, payload):
        traces.record_trace(
            trace_id,
            payload
            | {
                "snapshot_id": manifest["snapshot_id"],
                "retrieval_method": "bm25",
                "trial": True,
            },
        )

    agent = AgentChatService(
        settings, TrialLive(documents, retriever), lambda r: r, lambda _: [], record
    )
    app.state.trial_agent = agent
    app.state.trial_chat_enabled = True

    @app.exception_handler(AppError)
    async def app_error(_: Request, exc: AppError):
        message = (
            "Không gọi được LLM. Kiểm tra provider/model/key trong .env "
            "rồi khởi động lại backend OCR."
            if isinstance(exc, LLMError)
            else exc.message
        )
        return JSONResponse(
            status_code=exc.status_code, content={"error": {"code": exc.code, "message": message}}
        )

    @app.exception_handler(Exception)
    async def internal_error(_: Request, exc: Exception):
        return JSONResponse(status_code=500, content={"detail": "Lỗi backend OCR thử nghiệm"})

    @app.get("/api/v1/health")
    def health():
        return {"status": "ok", "snapshot_id": manifest["snapshot_id"], "trial": True}

    @app.post("/api/v1/agent/chat", response_model=AgentChatResponse)
    def chat(req: AgentChatRequest, debug: bool = False):
        return agent.answer(req, debug=debug)

    def local_pdf(doc_id):
        doc = documents.get(doc_id)
        if not doc or doc["format"] != "pdf":
            return None
        root = (settings.data_dir / "raw/manuals/pdf").resolve()
        path = (root / f"{doc_id}.pdf").resolve()
        if not path.is_relative_to(root) or not path.is_file():
            return None
        return path

    @app.get("/api/v1/catalog/documents/{doc_id}")
    def download(doc_id: str):
        path = local_pdf(doc_id)
        if path is None:
            raise HTTPException(404, "Không có PDF nguồn local cho tài liệu này")
        if sha256(path) != documents[doc_id]["checksum_sha256"]:
            raise HTTPException(409, "PDF local không khớp nguồn đã review")
        return FileResponse(path, media_type="application/pdf", filename=path.name)

    @app.get("/api/v1/catalog/vehicles")
    def catalog():
        names, _ = read_catalog(settings.data_dir / "manifest/vehicles.yaml")
        rows = [
            {
                **{
                    k: doc[k]
                    for k in (
                        "doc_id",
                        "title",
                        "doc_type",
                        "model",
                        "model_year",
                        "format",
                        "source_uri",
                    )
                },
                "available": True,
                "file_url": f"/api/v1/catalog/documents/{key}" if local_pdf(key) else None,
            }
            for key, doc in documents.items()
        ]
        vehicles = []
        for vehicle in names:
            model = vehicle["model"]
            selected = [d for d in rows if d["model"] and same_model(model, d["model"])]
            if selected:
                vehicles.append({**vehicle, "documents": selected})
        return {
            "vehicles": vehicles,
            "shared_documents": [d for d in rows if not d["model"]],
            "snapshot_id": manifest["snapshot_id"],
            "warnings": [
                "Đang thử bản OCR đã review bằng BM25 + LLM; "
                "chưa phải hybrid/eval hoặc corpus phát hành."
            ],
        }
