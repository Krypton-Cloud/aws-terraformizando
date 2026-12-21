"""Cliente falso baseado nos modelos reais do botocore (sem rede)."""

from types import SimpleNamespace

import botocore.session
from botocore import xform_name
from botocore.exceptions import ClientError

from terraformizando.clouds.aws.guard import ReadOnlyViolation
from terraformizando.clouds.aws.policy import deny_reason

_BOTOCORE = botocore.session.get_session()


class FakeClient:
    def __init__(self, service, region, responses=None, errors=None, log=None):
        self.service = service
        self.region = region
        model = _BOTOCORE.get_service_model(service)
        self.meta = SimpleNamespace(service_model=model, region_name=region)
        self._methods = {xform_name(op): op for op in model.operation_names}
        self.responses = responses or {}
        self.errors = errors or {}
        self.log = log if log is not None else []

    def can_paginate(self, method):
        return False

    def __getattr__(self, method):
        if method.startswith("_") or method not in self._methods:
            raise AttributeError(method)
        operation = self._methods[method]

        def call(**params):
            reason = deny_reason(self.service, operation)
            if reason:
                raise ReadOnlyViolation(f"{self.service}:{operation} ({reason})")
            self.log.append((self.service, self.region, operation, params))
            if operation in self.errors and isinstance(self.errors[operation], Exception):
                raise self.errors[operation]
            if operation in self.errors:
                raise ClientError({"Error": {"Code": self.errors[operation], "Message": "x"}}, operation)
            response = self.responses.get(operation, {})
            return response(params) if callable(response) else response

        return call


class FakeAccount:
    """Responde por (serviço, região) -> {operação: resposta}."""

    def __init__(self, data, errors=None):
        self.data = data
        self.errors = errors or {}
        self.log = []

    def factory(self, service, region):
        key_data = self.data.get((service, region), self.data.get((service, "*"), {}))
        key_err = self.errors.get((service, region), self.errors.get((service, "*"), {}))
        return FakeClient(service, region, key_data, key_err, self.log)
