"""Machine Learning Agent model information (training data, algorithms, evaluation metrics)."""

from typing import Annotated

from fastapi import APIRouter, Depends

from app.dependencies import get_role_model
from app.ml.role_model import RoleModel
from app.models.ml import MLModelInfo

router = APIRouter(tags=["machine learning"])


@router.get("/ml/model", response_model=MLModelInfo, summary="ML model status and evaluation metrics")
async def model_info(role_model: Annotated[RoleModel, Depends(get_role_model)]) -> MLModelInfo:
    return role_model.info
