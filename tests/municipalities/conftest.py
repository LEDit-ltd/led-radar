"""Every test uses its own database in a temporary folder and no network."""
import socket
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))

from municipalities.config import Config  # noqa: E402
from municipalities.database import make_engine, migrate, session_factory  # noqa: E402
from municipalities.models import Municipality, MunicipalityAlias, RegistrySource  # noqa: E402
from municipalities.normalizer import municipality_key  # noqa: E402


@pytest.fixture(autouse=True)
def no_network(monkeypatch):
    def refuse(*a, **k):
        raise AssertionError("a test tried to use the network")
    monkeypatch.setattr(socket.socket, "connect", refuse)


@pytest.fixture
def cfg(tmp_path):
    c = Config(data_dir=tmp_path / "data", database_url="", check_mx=False)
    c.ensure_dirs()
    migrate(c)
    return c


@pytest.fixture
def make(cfg):
    engine = make_engine(cfg)
    yield session_factory(engine)
    engine.dispose()


def add_municipality(s, name, code, afm=None, region="ΑΤΤΙΚΗΣ", unit="ΔΥΤΙΚΟΥ ΤΟΜΕΑ ΑΘΗΝΩΝ", site=None, uid=None):
    m = Municipality(name_el=name, normalized_name=municipality_key(name), official_code=code, afm=afm, region=region,
                     regional_unit=unit, website=site, diavgeia_uid=uid, kimdis_key=uid)
    m.aliases.append(MunicipalityAlias(alias=municipality_key(name), source="ELSTAT", verified=True))
    if site:
        m.registry_sources.append(RegistrySource(field="website", source="KEDE", value=site, source_url="https://kede.gr/"))
    s.add(m)
    s.commit()
    return m
