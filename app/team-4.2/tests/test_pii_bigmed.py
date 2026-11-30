"""BigMed label-policy and rendering contracts, independent of model accuracy."""
from dataclasses import replace

import pytest

from rag.quality import pii
from rag.quality.pii_detection import (
    LABELS, LEGAL_PRESERVED_LABELS, PIIConfig, PIISpan, decode_bio, fingerprint,
)

# The 54 entity names in pinned checkpoint f253fd932f0508be1eac3d1323e41bc3efe2ef70.
BIGMED_LABELS = """ACCOUNTNAME AGE AMOUNT BANKACCOUNT BIC BITCOINADDRESS BUILDINGNUMBER
CITY COUNTY CREDITCARD CREDITCARDISSUER CURRENCY CURRENCYCODE CURRENCYNAME CURRENCYSYMBOL
CVV DATE DATEOFBIRTH EMAIL ETHEREUMADDRESS EYECOLOR FIRSTNAME GENDER GPSCOORDINATES HEIGHT
IBAN IMEI IPADDRESS JOBDEPARTMENT JOBTITLE LASTNAME LITECOINADDRESS MACADDRESS MASKEDNUMBER
MIDDLENAME OCCUPATION ORDINALDIRECTION ORGANIZATION PASSWORD PHONE PIN PREFIX SECONDARYADDRESS
SEX SSN STATE STREET TIME URL USERAGENT USERNAME VIN VRM ZIPCODE""".split()


@pytest.mark.parametrize("label", BIGMED_LABELS)
def test_all_policy_decodes_every_checkpoint_label(label):
    result = decode_bio("example", [(0, 7)], [1], [.99], {1: "B-" + label}, entity_policy="all")
    assert result == [PIISpan(0, 7, LABELS[label], .99, "model")]


@pytest.mark.parametrize("label", sorted(LEGAL_PRESERVED_LABELS))
def test_legal_policy_preserves_general_legal_facts(label):
    assert decode_bio("example", [(0, 7)], [1], [.99], {1: "B-" + label}) == []


def test_b_only_subwords_of_secret_are_one_complete_span():
    assert decode_bio("Secret123!", [(0, 6), (6, 9), (9, 10)], [1, 1, 1], [.99]*3,
                      {1: "B-PASSWORD"}) == [PIISpan(0, 10, "password", .99, "model")]
    # Separate B entities across whitespace remain separate for non-name labels.
    assert len(decode_bio("abc xyz", [(0, 3), (4, 7)], [1, 1], [.99]*2,
                          {1: "B-PASSWORD"})) == 2


@pytest.mark.parametrize("kind", ["password", "credit_card", "ip_address", "username", "vin"])
def test_new_kinds_mask_unmask_and_do_not_remask_placeholder(monkeypatch, kind):
    monkeypatch.setenv("PII_BACKEND", "model")
    monkeypatch.setenv("PII_MODEL_DIR", "unused")
    value = "Secret123!"
    def detect(text, cfg):
        return [PIISpan(text.index(value), text.index(value)+len(value), kind, .99, "model")] if value in text else []
    monkeypatch.setattr(pii, "model_spans", detect)
    state = pii.MaskState(prefix="USER_")
    text = "Value: " + value
    masked = pii.mask_text(text, state=state).masked_text
    assert masked == f"Value: [USER_{kind.upper()}_1]"
    assert pii.mask_text(masked, state=state).masked_text == masked
    assert state.unmask(masked) == text


def test_entity_policy_is_validated_and_part_of_cache_identity():
    assert PIIConfig.from_env({"PII_ENTITY_POLICY": "all"}).entity_policy == "all"
    with pytest.raises(ValueError):
        PIIConfig(entity_policy="unknown")


def test_policy_changes_fingerprint(tmp_path):
    import json
    from rag.quality.pii_detection import sha256_file
    for name in ("config.json", "tokenizer.json", "model.safetensors"):
        (tmp_path / name).write_text("{}")
    manifest = {"format": 1, "repo": "test", "revision": "a" * 40,
                "files": {p.name: sha256_file(p) for p in tmp_path.iterdir()}}
    (tmp_path / "pii-manifest.json").write_text(json.dumps(manifest))
    cfg = PIIConfig(backend="model", model_dir=str(tmp_path))
    assert fingerprint(cfg) != fingerprint(replace(cfg, entity_policy="all"))
