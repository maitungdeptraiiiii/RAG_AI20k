import pytest

from src.core.errors import RetrievalError
from src.domain.documents import DocType, SearchFilter, VehicleGroup
from src.retrieval.filters import allowed_doc_ids

DOCS = {
    "vf3-manual": {
        "doc_type": "manual",
        "model": "VF 3",
        "model_year": 2026,
        "language": "vi",
        "vehicle_group": "MINICAR",
    },
    "vf3-warranty": {
        "doc_type": "warranty_policy",
        "model": "VF 3",
        "model_year": None,
        "language": "vi",
        "vehicle_group": "MINICAR",
    },
    "theon-manual": {
        "doc_type": "manual",
        "model": "Theon",
        "model_year": 2021,
        "language": "vi",
        "vehicle_group": None,
    },
    "general": {
        "doc_type": "faq",
        "model": None,
        "model_year": None,
        "language": "vi",
        "vehicle_group": None,
    },
}


@pytest.mark.parametrize(
    ("filters", "expected"),
    [
        (SearchFilter(model="VF 3"), {"vf3-manual", "vf3-warranty", "general"}),
        (SearchFilter(model="vf3"), {"vf3-manual", "vf3-warranty", "general"}),
        (SearchFilter(model="Theon"), {"theon-manual", "general"}),
        (SearchFilter(model="VF 3", model_year=2025), {"vf3-warranty", "general"}),
        (SearchFilter(model="VF 3", doc_type=[DocType.MANUAL]), {"vf3-manual"}),
        (
            SearchFilter(vehicle_group=VehicleGroup.MINICAR),
            {"vf3-manual", "vf3-warranty", "general"},
        ),
        (SearchFilter(doc_ids=["vf3-manual", "theon-manual"], model="Theon"), {"theon-manual"}),
        (SearchFilter(model="VF 9"), {"general"}),
    ],
)
def test_metadata_filters(filters, expected):
    assert allowed_doc_ids(filters, DOCS) == expected


def test_no_filter_means_no_restriction():
    assert allowed_doc_ids(None, DOCS) is None
    assert allowed_doc_ids(SearchFilter(), DOCS) is None


def test_doc_ids_only_needs_no_catalog():
    assert allowed_doc_ids(SearchFilter(doc_ids=["a"])) == {"a"}
    assert allowed_doc_ids(SearchFilter(doc_ids=[])) == set()


def test_metadata_filter_without_catalog_fails_instead_of_mixing_vehicles():
    with pytest.raises(RetrievalError):
        allowed_doc_ids(SearchFilter(model="VF 3"), {})
