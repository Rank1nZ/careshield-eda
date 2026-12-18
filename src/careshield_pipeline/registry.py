"""Model registry on top of model_run: candidates, champion (ACTIVE), promotion decisions."""
from datetime import datetime
from sqlalchemy import func, select
from careshield_core import config
from careshield_core.models import ModelRun, ModelRunInput


def champion(session, family: str):
    return session.scalar(select(ModelRun).where(ModelRun.model_family == family, ModelRun.status == "ACTIVE"))


def next_version(session, family: str) -> str:
    n = session.scalar(select(func.count()).select_from(ModelRun).where(ModelRun.model_family == family)) or 0
    return f"{n + 1}.0"


def artifact_path(family: str, version: str):
    return config.MODELS / family / f"{family}_v{version}.joblib"


def register(session, *, family, name, target, metrics, parameters, rows, input_asset_ids, artifact=None) -> ModelRun:
    run = ModelRun(model_family=family, model_name=name, model_version=next_version(session, family), target=target[:40],
                   metrics=metrics, parameters=parameters, training_rows=rows, status="CANDIDATE",
                   artifact_uri=artifact.relative_to(config.ROOT).as_posix() if artifact else None)   # relative to the repository
    run.inputs = [ModelRunInput(data_asset_id=i) for i in sorted(set(input_asset_ids))]
    session.add(run); session.flush()
    return run


def decide(session, run: ModelRun, accept: bool, note: str) -> bool:
    """Promote the candidate (the old champion is retired first: one ACTIVE run per family) or reject it."""
    run.decision_note = note[:300]
    if accept:
        old = champion(session, run.model_family)
        if old is not None and old.model_run_id != run.model_run_id:
            old.status = "RETIRED"
            session.flush()                      # the partial unique index allows only one ACTIVE row
        run.status, run.promoted_at = "ACTIVE", datetime.now()
    else:
        run.status = "REJECTED"
    session.flush()
    return accept
