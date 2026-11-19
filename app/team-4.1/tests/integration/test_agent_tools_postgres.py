"""Synthetic policy rows only, in disposable PostgreSQL schemas; no paid provider calls."""

import json
from concurrent.futures import ThreadPoolExecutor
from datetime import date
from types import SimpleNamespace

import pytest
import yaml
from alembic import command
from fastapi.testclient import TestClient
from pydantic import SecretStr
from sqlalchemy import func, inspect, select, update
from sqlalchemy.exc import IntegrityError

from src.api.deps import get_services
from src.api.main import create_app
from src.core.config import Settings, get_settings
from src.domain.documents import SearchFilter
from src.domain.structured import FACT_MODELS, ReviewedBundle
from src.domain.tools import ToolFailure
from src.indexing.bm25 import BM25Index
from src.ingestion.chunkers.fixed import FixedSizeChunker
from src.ingestion.locations import prepare_locations
from src.ingestion.pipeline import IngestionPipeline
from src.retrieval.bm25 import BM25Retriever
from src.review.service import ReviewConflict, ReviewService
from src.storage import tool_models as tm
from src.storage.models import chunks, documents
from src.storage.repositories.locations import PostgresLocationStore
from src.storage.repositories.tool_data import ToolDataStore, digest, official_uri
from src.tools.runtime import ToolRuntime
from tests.unit.tool_fixtures import dataset

pytestmark = pytest.mark.integration


class _Bm25Live:
    """Retriever đang phục vụ cho search_docs trong test: BM25 trên chunk đã ingest."""

    def __init__(self, store):
        self.documents = {d.doc_id: d.model_dump(mode="json") for d in store.list_documents()}
        index = BM25Index()
        index.rebuild(store.list_chunks())
        self._retriever = BM25Retriever(index, self.documents)

    def __getitem__(self, method):
        return self._retriever


@pytest.fixture
def tool_db(postgres_store, markdown_file, make_document, tmp_path):
    documents, engine, config = postgres_store
    doc = make_document(
        markdown_file,
        doc_id="fx-source",
        model="VF 9",
        source_uri="https://vinfastauto.com/fixture-test-only",
        effective_date=date(2020, 1, 1),
    )
    chunker = FixedSizeChunker()
    IngestionPipeline(documents, chunker).ingest(markdown_file, doc)
    fixture = dataset()
    values = {
        kind: [
            {key: value for key, value in row.items() if key in model.model_fields}
            for row in fixture.facts.get(kind, [])
        ]
        for kind, model in FACT_MODELS.items()
    }
    bundle = ReviewedBundle(
        doc_id=doc.doc_id,
        checksum_sha256=doc.checksum_sha256,
        doc_family="fx-family",
        reviewed_by="fixture-reviewer",
        extractor_version="fixture-v1",
        **values,
    )
    store = ToolDataStore(documents.sessions)
    batch_id = store.import_bundle(bundle)
    snapshot_id = store.create_snapshot(
        fixture.catalog, digest(fixture.catalog), chunker.config_hash(), None
    )
    review = ReviewService(store)
    review.activate_snapshot(snapshot_id, "admin:fixture", "Integration test only")
    data_dir = tmp_path / "data"
    (data_dir / "manifest").mkdir(parents=True)
    (data_dir / "manifest" / "vehicles.yaml").write_text(
        yaml.safe_dump({"vehicles": fixture.catalog})
    )
    runtime = ToolRuntime(
        Settings(_env_file=None, data_dir=data_dir), documents.sessions, live=_Bm25Live(documents)
    )
    return SimpleNamespace(
        store=store,
        review=review,
        runtime=runtime,
        bundle=bundle,
        batch_id=batch_id,
        snapshot_id=snapshot_id,
        engine=engine,
        config=config,
        chunker=chunker,
        catalog=fixture.catalog,
    )


def test_migration_head_down_up_preserves_ingested_sources(tool_db):
    db = tool_db
    command.downgrade(db.config, "locations_v1")
    with db.engine.connect() as conn:
        schema = conn.exec_driver_sql("select current_schema()").scalar_one()
    tables = inspect(db.engine).get_table_names(schema=schema)
    assert "fact_batches" not in tables and "documents" in tables
    command.upgrade(db.config, "head")
    assert "review_revisions" in inspect(db.engine).get_table_names(schema=schema)
    assert db.store.import_bundle(db.bundle)


def test_import_is_atomic_idempotent_and_source_validated(tool_db):
    db = tool_db
    assert db.store.import_bundle(db.bundle) == db.batch_id
    with db.store.sessions() as session:
        assert session.scalar(select(func.count()).select_from(tm.fact_batches)) == 1
        assert session.scalar(select(tm.specs.c.value_num)) == 500
    with pytest.raises(ValueError, match="checksum"):
        db.store.import_bundle(db.bundle.model_copy(update={"checksum_sha256": "0" * 64}))
    assert not official_uri("https://vinfastauto.com.evil.test/doc")
    assert not official_uri("http://vinfastauto.com/doc")
    assert not official_uri("https://user:pass@vinfastauto.com/doc")
    assert official_uri("https://vanban.chinhphu.gov.vn/doc", government=True)


def test_snapshot_freezes_facts_chunks_catalog_and_supports_rollback(tool_db):
    db = tool_db
    before = db.store.dataset([], "", db.snapshot_id)
    price = db.bundle.prices[0].model_copy(update={"list_price_vnd": 200_000_000})
    revised = db.bundle.model_copy(update={"prices": [price], "extractor_version": "fixture-v2"})
    db.store.import_bundle(revised)
    with db.store.sessions.begin() as session:
        session.execute(
            update(chunks).values(text="New metadata/content in mutable ingestion store")
        )
    catalog = db.catalog + [{"model": "Fixture Extra", "group": "SUV", "aliases": []}]
    sid = db.store.create_snapshot(catalog, digest(catalog), db.chunker.config_hash(), None)
    assert db.store.dataset([], "").snapshot_id == db.snapshot_id
    db.review.activate_snapshot(sid, "admin:fixture", "Test version 2")
    assert db.store.dataset([], "").facts["prices"][0]["list_price_vnd"] == 200_000_000
    pinned = db.store.dataset([], "", db.snapshot_id)
    assert pinned == before
    db.review.activate_snapshot(db.snapshot_id, "admin:fixture", "Test rollback")
    assert db.store.dataset([], "").snapshot_id == db.snapshot_id
    with db.store.sessions() as session:
        assert "rollback" in session.scalars(select(tm.audit_log.c.action)).all()


def test_activation_rejects_missing_vectors_and_synthetic(tool_db):
    db = tool_db
    vector_sid = db.store.create_snapshot(
        db.catalog, digest(db.catalog), db.chunker.config_hash(), "fixture-model"
    )
    with pytest.raises(ValueError, match="vector"):
        db.review.activate_snapshot(vector_sid, "admin:fixture", "Incomplete vectors")
    synthetic = db.bundle.model_copy(
        update={"source_tier": "synthetic", "extractor_version": "fixture-synthetic"}
    )
    with pytest.raises(ValueError, match="synthetic"):
        db.store.import_bundle(synthetic)
    db.store.import_bundle(synthetic, allow_synthetic=True)
    sid = db.store.create_snapshot(db.catalog, digest(db.catalog), db.chunker.config_hash(), None)
    with pytest.raises(ToolFailure, match="synthetic"):
        db.review.activate_snapshot(sid, "admin:fixture", "Must fail")
    assert db.store.dataset([], "").snapshot_id == db.snapshot_id


def test_database_rejects_invalid_fee_and_spec_values(tool_db):
    db = tool_db
    base = dict(
        row_id="invalid",
        batch_id=db.batch_id,
        doc_id=db.bundle.doc_id,
        source_locator="fixture",
        source_quote="fixture",
        from_image=False,
    )
    with pytest.raises(IntegrityError), db.store.sessions.begin() as session:
        session.execute(
            tm.fee_rules.insert().values(
                **base,
                fee_type="plate_fee",
                region="*",
                vehicle_class="electric_car",
                calc="rate_of_price",
                rate=None,
                amount_vnd=None,
                valid_from=date(2020, 1, 1),
                condition="",
            )
        )
    with pytest.raises(IntegrityError), db.store.sessions.begin() as session:
        session.execute(
            tm.specs.insert().values(
                **base,
                model="VF 9",
                attribute="range_km",
                raw_value="500",
                value_num=500,
                value_text="double value",
            )
        )


def test_all_tools_run_against_published_data(tool_db, make_locator_snapshot):
    db = tool_db
    path, meta = make_locator_snapshot(
        rows=[
            {
                "entity_id": "fx-hanoi",
                "name": "Xưởng giả lập Hà Nội",
                "address": "Hà Nội",
                "lat": "21.02",
                "lng": "105.84",
                "multiple_type": ["2473"],
            }
        ]
    )
    PostgresLocationStore(db.store.sessions).write_many(prepare_locations(path, meta).records)
    ctx = db.runtime.context(question="Tạo yêu cầu bảo hành giúp tôi", method="bm25")
    ctx.as_of = date(2026, 11, 9)
    calls = [
        ("filter_vehicles", {}),
        (
            "get_vehicle_info",
            {"vehicles": [{"model": "VF 9", "version": "vf9eco"}], "include": ["prices", "specs"]},
        ),
        (
            "estimate_on_road_cost",
            {"model": "VF 9", "version": "vf9eco", "province": "hanoi"},
        ),
        (
            "estimate_installment",
            {
                "model": "VF 9",
                "version": "vf9eco",
                "down_payment_percent": 20,
                "term_months": 12,
                "annual_interest_rate_percent": 9,
            },
        ),
        (
            "check_warranty",
            {
                "model": "VF9",
                "component": "pin",
                "purchase_date": "2026-01-01",
                "odometer_km": 3000,
            },
        ),
        ("maintenance_schedule", {"model": "VF9", "odometer_km": 1000, "months_in_use": 1}),
        ("find_location", {"kinds": ["workshop"], "vehicle_segment": "car", "area": "Hà Nội"}),
        ("search_docs", {"query": "áp suất lốp"}),
        (
            "draft_request",
            {
                "kind": "warranty_request",
                "model": "VF9",
                "summary": "Yêu cầu kiểm thử",
                "warranty_check_ref": "check_warranty",
            },
        ),
    ]
    assert len(db.runtime.registry.schemas(allow_write=True)) == 9
    for name, args in calls:
        result = db.runtime.registry.call(name, args, ctx, call_id=name)
        assert result.status == "ok", (name, result)
        assert result.sources, name
    assert ctx.actions[0]["kind"] == "contact_form"
    cost = db.runtime.registry.call("estimate_on_road_cost", calls[2][1], ctx)
    assert cost.result["complete"] is False
    assert cost.result["not_included"]


def test_reviews_idempotency_contact_revisions_and_trace_privacy(tool_db):
    db = tool_db
    ctx = db.runtime.context(
        question="Đăng ký lái thử", session_id="fixture-session", request_id="fixture-request"
    )
    payload = {"summary": "Liên hệ me@example.test", "preferred_date": date(2027, 1, 1)}
    with ThreadPoolExecutor(max_workers=2) as executor:
        results = list(
            executor.map(
                lambda _: db.review.create_request("test_drive_request", payload, [], ctx), range(2)
            )
        )
    assert len({row[0] for row in results}) == 1
    review_id = results[0][0]
    token = next(token for _, token in results if token)
    assert sum(token is not None for _, token in results) == 1
    with pytest.raises(ReviewConflict):
        db.review.create_request("test_drive_request", {"summary": "different"}, [], ctx)
    with pytest.raises(ToolFailure):
        db.review.set_contact(review_id, "wrong", {"name": "Fixture", "phone": "0912345678"})
    with pytest.raises(ValueError, match="liên hệ"):
        db.review.transition(review_id, "submit", "admin:fixture", 1)
    db.review.set_contact(review_id, token, {"name": "Fixture", "phone": "0912345678"})
    with pytest.raises(ToolFailure):
        db.review.set_contact(review_id, token, {"name": "Fixture", "phone": "0912345678"})
    row = db.review.get(review_id)
    assert "contact_token_hash" not in row
    assert row["revisions"][0]["payload"]["preferred_date"] == "2027-01-01"
    assert "me@example.test" not in json.dumps(row["revisions"], default=str)
    submitted = db.review.transition(review_id, "submit", "admin:fixture", row["version"])
    with pytest.raises(ReviewConflict):
        db.review.transition(review_id, "approve", "admin:fixture", row["version"])
    approved = db.review.transition(review_id, "approve", "admin:fixture", submitted["version"])
    edited = db.review.transition(
        review_id, "edit", "admin:fixture", approved["version"], payload={"summary": "Corrected"}
    )
    assert edited["state"] == "in_review" and edited["rev"] == 2
    db.store.record_trace(
        "fixture-trace", {"question": "0912345678 me@example.test", "snapshot_id": db.snapshot_id}
    )
    serialized = json.dumps(db.store.trace("fixture-trace"))
    assert "0912345678" not in serialized and "me@example.test" not in serialized


def test_api_tools_trace_and_admin_routes_are_protected(tool_db, monkeypatch):
    db = tool_db
    settings = Settings(_env_file=None, admin_api_keys=SecretStr("fixture=fixture-secret"))
    app = create_app()
    app.dependency_overrides[get_services] = lambda: SimpleNamespace(tools=db.runtime)
    app.dependency_overrides[get_settings] = lambda: settings
    # admin_actor calls the central settings function directly.
    monkeypatch.setattr("src.api.routes.tools.get_settings", lambda: settings)
    with TestClient(app) as client:
        assert len(client.get("/api/v1/tools").json()["tools"]) == 9
        reply = client.post(
            "/api/v1/tools/filter_vehicles",
            json={"arguments": {"group": "SUV"}, "question": "Tra danh mục SUV"},
        )
        assert reply.status_code == 200, reply.text
        body = reply.json()
        assert body["snapshot_id"] == db.snapshot_id and body["result"]["status"] == "ok"
        trace_url = "/api/v1/traces/" + body["trace_id"]
        assert client.get(trace_url).status_code == 403
        assert client.get(trace_url, headers={"X-API-Key": "fixture-secret"}).status_code == 200
        bad = client.post(
            "/api/v1/tools/check_warranty", json={"arguments": {"odometer_km": -1}}
        ).json()
        assert bad["result"]["code"] == "invalid_input"
        assert (
            client.post(
                "/api/v1/snapshots/missing/activate",
                json={"reason": "test"},
                headers={"X-API-Key": "fixture-secret"},
            ).status_code
            == 422
        )


def test_vehicle_facts_and_search_respect_outer_document_scope(tool_db):
    db = tool_db
    ctx = db.runtime.context(method="bm25", filters=SearchFilter(doc_ids=["not-in-snapshot"]))
    prices = db.runtime.registry.call("filter_vehicles", {}, ctx)
    assert prices.status == "no_data" and prices.sources == []
    search = db.runtime.registry.call("search_docs", {"query": "áp suất"}, ctx)
    assert search.status == "no_data"


def test_fee_source_must_be_government_and_cannot_supply_vehicle_facts(tool_db):
    db = tool_db
    from src.domain.structured import FeeRule

    fee = FeeRule(
        source_locator="Điều 1 giả lập",
        source_quote="Giá trị kiểm thử",
        fee_type="plate_fee",
        vehicle_class="electric_car",
        calc="fixed_vnd",
        amount_vnd=1000,
        valid_from=date(2020, 1, 1),
    )
    payload = db.bundle.model_dump(mode="python")
    payload.update({kind: [] for kind in FACT_MODELS})
    bundle = ReviewedBundle.model_validate(payload | {"fee_rules": [fee]})
    with pytest.raises(ValueError, match="nhà nước"):
        db.store.import_bundle(bundle)
    with db.store.sessions.begin() as session:
        session.execute(
            update(documents).values(source_uri="https://vanban.chinhphu.gov.vn/fixture-only")
        )
    assert db.store.import_bundle(bundle)
    with pytest.raises(ValueError, match="chính hãng"):
        db.store.import_bundle(
            bundle.model_copy(update={"vehicle_versions": db.bundle.vehicle_versions})
        )


def test_cli_import_and_snapshot_can_be_run_without_llm(tool_db, tmp_path, monkeypatch, capsys):
    from scripts.ingest_tool_data import main

    db = tool_db
    config_path = tmp_path / "config.yaml"
    config_path.write_text("ingestion: {chunker: fixed, figures: {enabled: false}}")
    settings = db.runtime.settings.model_copy(
        update={
            "database_url": db.engine.url.render_as_string(hide_password=False),
            "config_path": config_path,
        }
    )
    monkeypatch.setattr("scripts.ingest_tool_data.get_settings", lambda: settings)
    path = tmp_path / "reviewed.yaml"
    path.write_text(yaml.safe_dump(db.bundle.model_dump(mode="json")))
    assert (
        main(
            [
                "--bundle",
                str(path),
                "--reviewed-by",
                "fixture-reviewer",
                "--snapshot",
                "--activate",
                "--bm25-only",
                "--reason",
                "Fixture CLI",
            ]
        )
        == 0
    )
    assert "tool-snap-" in capsys.readouterr().out


def test_api_draft_contact_and_review_workflow(tool_db, monkeypatch):
    db = tool_db
    settings = Settings(_env_file=None, admin_api_keys=SecretStr("fixture=fixture-secret"))
    monkeypatch.setattr("src.api.routes.tools.get_settings", lambda: settings)
    app = create_app()
    app.dependency_overrides[get_services] = lambda: SimpleNamespace(tools=db.runtime)
    admin = {"X-API-Key": "fixture-secret"}
    with TestClient(app) as client:
        response = client.post(
            "/api/v1/tools/draft_request",
            json={
                "question": "Đăng ký lái thử VF9",
                "session_id": "fixture-session",
                "request_id": "fixture-api-draft",
                "arguments": {
                    "kind": "test_drive_request",
                    "model": "VF9",
                    "summary": "Lái thử kiểm thử",
                    "preferred_city": "hanoi",
                    "preferred_date": "2027-01-01",
                },
            },
        )
        assert response.status_code == 200, response.text
        action = response.json()["actions"][0]
        review_id = action["review_id"]
        url = f"/api/v1/reviews/{review_id}"
        assert client.get(url).status_code == 403
        contact = {"name": "Fixture", "phone": "0912345678"}
        assert client.post(url + "/contact", json=contact).status_code == 403
        assert (
            client.post(
                url + "/contact", json=contact, headers={"X-Contact-Token": action["token"]}
            ).status_code
            == 200
        )
        review = client.get(url, headers=admin).json()
        assert review["contact"] == contact
        submitted = client.post(
            url + "/actions", json={"action": "submit", "version": review["version"]}, headers=admin
        )
        assert submitted.json()["state"] == "in_review"
        trace = client.get("/api/v1/traces/" + response.json()["trace_id"], headers=admin).json()
        assert action["token"] not in json.dumps(trace) and "0912345678" not in json.dumps(trace)


def test_fee_regulation_registers_without_chunks_and_joins_snapshot(tool_db):
    from datetime import UTC, datetime

    from src.domain.documents import Document
    from src.domain.structured import FeeRule

    source = Document(
        doc_id="fx-fee-regulation",
        title="Thông tư lệ phí (fixture)",
        source_uri="https://congbaocdn.chinhphu.vn/fixture-test-only.pdf",
        format="pdf",
        doc_type="fee_regulation",
        checksum_sha256="b" * 64,
        retrieved_at=datetime(2026, 11, 18, tzinfo=UTC),
    )
    assert tool_db.store.register_tool_source(source) is True
    assert tool_db.store.register_tool_source(source) is False  # idempotent
    with pytest.raises(ValueError, match="checksum"):
        tool_db.store.register_tool_source(source.model_copy(update={"checksum_sha256": "c" * 64}))
    with pytest.raises(ValueError, match="fee_regulation"):
        tool_db.store.register_tool_source(
            source.model_copy(update={"doc_id": "fx-other", "doc_type": "manual"})
        )
    rule = FeeRule(
        source_locator=f"{source.source_uri}#page=1",
        source_quote="fixture",
        fee_type="plate_fee",
        vehicle_class="passenger_lt6",
        calc="fixed_vnd",
        amount_vnd=140_000,
        valid_from=date(2026, 1, 1),
    )
    tool_db.store.import_bundle(
        ReviewedBundle(
            doc_id=source.doc_id,
            checksum_sha256=source.checksum_sha256,
            doc_family=source.doc_id,
            reviewed_by="fixture-reviewer",
            extractor_version="fixture-fee-v1",
            fee_rules=[rule],
        )
    )
    with tool_db.engine.connect() as connection:
        assert (
            connection.execute(
                select(func.count()).select_from(chunks).where(chunks.c.doc_id == source.doc_id)
            ).scalar_one()
            == 0
        )

    # Không có chunk nhưng vẫn vào snapshot, vì chỉ cấp dữ liệu cho tool.
    snapshot_id = tool_db.store.create_snapshot(
        tool_db.catalog, digest(tool_db.catalog), tool_db.chunker.config_hash(), None
    )
    with tool_db.engine.connect() as connection:
        pinned = connection.execute(
            select(tm.snapshot_documents.c.doc_id).where(
                tm.snapshot_documents.c.snapshot_id == snapshot_id
            )
        ).scalars()
        assert source.doc_id in set(pinned)
