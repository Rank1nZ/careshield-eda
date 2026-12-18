"""The application uses the champion document model of the registry. The cache is checked on
every use, so a model promoted by the pipeline is picked up without restarting the application."""
import threading
from sqlalchemy import select
from careshield_core import config
from careshield_core.models import ModelRun
from careshield_pipeline import doc_model
from careshield_pipeline.documents import LoadedModel

_lock = threading.Lock()
_cache = {"version": None, "model": LoadedModel()}


def champion_document_model(session) -> LoadedModel:
    run = session.execute(select(ModelRun.model_version, ModelRun.artifact_uri)
                          .where(ModelRun.model_family == doc_model.FAMILY, ModelRun.status == "ACTIVE")).first()
    if run is None or not run.artifact_uri:
        return LoadedModel()
    with _lock:
        if _cache["version"] != run.model_version:
            _cache["model"] = LoadedModel(doc_model.load(config.ROOT / run.artifact_uri), run.model_version)
            _cache["version"] = run.model_version
        return _cache["model"]
