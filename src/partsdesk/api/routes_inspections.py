"""Inspection worksheet routes: drill fixtures, uploads, confirmation, evidence, export."""
from __future__ import annotations

import time
from typing import Literal

from fastapi import APIRouter, Body, Depends, File, Form, Query, UploadFile
from fastapi.responses import JSONResponse, Response
from starlette.concurrency import run_in_threadpool

from partsdesk.agents.finding import Subject
from partsdesk.api.auth import require_operator
from partsdesk.api.deps import CaptureId, InspectionId, analysis_slot, get_service, get_settings, limit_writes
from partsdesk.api.schemas import Confirmation, FixtureRequest, NewInspection
from partsdesk.config import Settings
from partsdesk.domain import CaptureKind, CaptureSource, Identifiers
from partsdesk.geometry.base import PhotoFacts
from partsdesk.inputs.training import read_training_photo
from partsdesk.inputs.upload import read_upload
from partsdesk.report import to_json
from partsdesk.service import InspectionService
from partsdesk.vision.images import image_type

router = APIRouter(prefix="/api/inspections", dependencies=[Depends(require_operator)])
Service = Depends(get_service)
ANALYZE = [Depends(limit_writes), Depends(analysis_slot)]


@router.post("", dependencies=[Depends(limit_writes)])
async def create(body: NewInspection = Body(default_factory=NewInspection), operator: str = Depends(require_operator),
                 service: InspectionService = Service) -> dict:
    return to_json(await run_in_threadpool(service.open_inspection, operator, body.training_case))


@router.get("/{inspection_id}")
async def read(inspection_id: InspectionId, service: InspectionService = Service) -> dict:
    return to_json(await run_in_threadpool(service.snapshot, inspection_id))


@router.get("/{inspection_id}/events")
async def events(inspection_id: InspectionId, after: int = Query(0, ge=0),
                 service: InspectionService = Service) -> dict:
    items = await run_in_threadpool(service.events_after, inspection_id, after)
    return {"events": [{"seq": e.seq, "at": e.at, "type": e.type, "from_stage": e.from_stage,
                        "to_stage": e.to_stage, "detail": e.detail} for e in items],
            "last_seq": items[-1].seq if items else after}


@router.get("/{inspection_id}/report")
async def export(inspection_id: InspectionId, service: InspectionService = Service) -> JSONResponse:
    body = {**to_json(await run_in_threadpool(service.snapshot, inspection_id)), "exported_at": time.time()}
    return JSONResponse(body, headers={"Content-Disposition": f'attachment; filename="parts-desk-{inspection_id}.json"',
                                       "Cache-Control": "no-store"})


@router.post("/{inspection_id}/fixtures", dependencies=ANALYZE)
async def fixture(inspection_id: InspectionId, body: FixtureRequest, service: InspectionService = Service) -> dict:
    photo = await run_in_threadpool(read_training_photo, body.file_name)
    return to_json(await run_in_threadpool(service.capture, inspection_id, body.kind, photo.data, CaptureSource.FIXTURE,
                                           photo.facts))


@router.post("/{inspection_id}/uploads/{kind}", dependencies=ANALYZE)
async def upload(inspection_id: InspectionId, kind: CaptureKind, photo: UploadFile = File(...),
                 camera: str | None = Form(None), service: InspectionService = Service,
                 settings: Settings = Depends(get_settings)) -> dict:
    """`camera` is optional JSON about the camera. Only the size of a part uses it."""
    uploaded = await read_upload(photo, camera)
    facts = PhotoFacts(uploaded.camera, settings.qr_width_mm)
    return to_json(await run_in_threadpool(service.capture, inspection_id, kind, uploaded.data, CaptureSource.UPLOAD,
                                           facts))


@router.post("/{inspection_id}/captures/{capture_id}/confirm", dependencies=[Depends(limit_writes)])
async def confirm(inspection_id: InspectionId, capture_id: CaptureId,
                  body: Confirmation = Body(default_factory=Confirmation),
                  service: InspectionService = Service) -> dict:
    corrections = Identifiers(body.part, body.serial) if (body.part or body.serial) else None
    return to_json(await run_in_threadpool(service.confirm, inspection_id, capture_id, corrections))


@router.post("/{inspection_id}/captures/{capture_id}/retake", dependencies=[Depends(limit_writes)])
async def retake(inspection_id: InspectionId, capture_id: CaptureId, service: InspectionService = Service) -> dict:
    return to_json(await run_in_threadpool(service.retake, inspection_id, capture_id))


@router.post("/{inspection_id}/close", dependencies=[Depends(limit_writes)])
async def close(inspection_id: InspectionId, service: InspectionService = Service) -> dict:
    return to_json(await run_in_threadpool(service.close, inspection_id))


@router.get("/{inspection_id}/captures/{capture_id}/findings/{subject}")
async def finding_crop(inspection_id: InspectionId, capture_id: CaptureId, subject: Subject,
                       service: InspectionService = Service) -> Response:
    data = await run_in_threadpool(service.finding_crop, inspection_id, capture_id, subject)
    return Response(data, media_type="image/png", headers={"Cache-Control": "no-store"})


@router.get("/{inspection_id}/captures/{capture_id}/{view}")
async def evidence(inspection_id: InspectionId, capture_id: CaptureId, view: Literal["original", "crop"],
                   service: InspectionService = Service) -> Response:
    data = await run_in_threadpool(service.evidence, inspection_id, capture_id, view)
    return Response(data, media_type=f"image/{image_type(data)}", headers={"Cache-Control": "no-store"})
