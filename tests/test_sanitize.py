from terraformizando.clouds.aws.discovery.sanitize import REDACTED, sanitize


def test_lambda_environment_values_removed():
    raw = {"FunctionName": "f", "Environment": {"Variables": {"DB_PASS": "s3cr3t", "STAGE": "prod"}}}
    out = sanitize(raw)
    assert out["Environment"]["Variables"] == {"DB_PASS": REDACTED, "STAGE": REDACTED}
    assert out["FunctionName"] == "f"


def test_ecs_environment_list():
    raw = {"containerDefinitions": [{"environment": [{"name": "TOKEN", "value": "abc"}]}]}
    out = sanitize(raw)
    assert out["containerDefinitions"][0]["environment"] == [{"name": "TOKEN", "value": REDACTED}]


def test_sensitive_keys_and_safe_identifiers():
    raw = {"MasterUserPassword": "x", "AuthToken": "y", "SecretArn": "arn:aws:...", "KmsKeyId": "k", "Name": "n"}
    out = sanitize(raw)
    assert out["MasterUserPassword"] == REDACTED
    assert out["AuthToken"] == REDACTED
    assert out["SecretArn"] == "arn:aws:..."
    assert out["KmsKeyId"] == "k"


def test_original_not_modified():
    raw = {"Password": "x"}
    sanitize(raw)
    assert raw == {"Password": "x"}
