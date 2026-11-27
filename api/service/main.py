from collections.abc import Iterator
from contextlib import asynccontextmanager
from pathlib import Path
from typing import Annotated

from fastapi import Depends, FastAPI, HTTPException, Request, Response
from fastapi.responses import FileResponse, JSONResponse
from prometheus_client import CONTENT_TYPE_LATEST, CollectorRegistry, Gauge, generate_latest
from pydantic import BaseModel, ConfigDict
from sqlalchemy import delete, select, update
from sqlalchemy.exc import InterfaceError, OperationalError, ProgrammingError, TimeoutError
from sqlalchemy.orm import Session

from service.database import Task, make_engine
from service.telemetry import HttpTelemetry


class TaskCreate(BaseModel):
    title: str


class TaskRead(TaskCreate):
    model_config = ConfigDict(from_attributes=True)

    id: int
    completed: bool


@asynccontextmanager
async def lifespan(application: FastAPI):
    application.state.engine = make_engine()
    try:
        yield
    finally:
        application.state.engine.dispose()


def get_session(request: Request) -> Iterator[Session]:
    with Session(request.app.state.engine, expire_on_commit=False) as session:
        yield session


DatabaseSession = Annotated[Session, Depends(get_session)]


def get_existing_task(task: Task | None) -> Task:
    if task is None:
        raise HTTPException(status_code=404, detail="Task not found")
    return task


def create_app() -> FastAPI:
    application = FastAPI(title="DevOps Delivery Lab API", lifespan=lifespan)
    registry = CollectorRegistry()
    database_ready = Gauge(
        "taskflow_ready", "Last Kubernetes/API readiness result.", registry=registry
    )
    application.add_middleware(HttpTelemetry, registry=registry)

    async def database_unavailable(_request: Request, _error: Exception):
        return JSONResponse(status_code=503, content={"detail": "Database unavailable"})

    for error in (OperationalError, InterfaceError, TimeoutError):
        application.add_exception_handler(error, database_unavailable)

    @application.get("/health")
    def health():
        return {"status": "ok"}

    @application.get("/readyz")
    def ready(db: DatabaseSession):
        try:
            db.execute(select(Task.id).limit(0))
        except (OperationalError, InterfaceError, ProgrammingError, TimeoutError):
            database_ready.set(0)
            return JSONResponse(status_code=503, content={"status": "not_ready"})
        database_ready.set(1)
        return {"status": "ready"}

    @application.get("/metrics", include_in_schema=False)
    def metrics():
        return Response(generate_latest(registry), media_type=CONTENT_TYPE_LATEST)

    @application.get("/", include_in_schema=False)
    def web_interface():
        return FileResponse(Path(__file__).parent / "static" / "index.html")

    @application.get("/tasks", response_model=list[TaskRead])
    def get_tasks(db: DatabaseSession):
        return list(db.scalars(select(Task).order_by(Task.id)))

    @application.post("/tasks", status_code=201, response_model=TaskRead)
    def create_task(task: TaskCreate, db: DatabaseSession):
        row = Task(title=task.title)
        db.add(row)
        db.commit()
        return row

    @application.get("/tasks/{task_id}", response_model=TaskRead)
    def get_task(task_id: int, db: DatabaseSession):
        return get_existing_task(db.get(Task, task_id))

    @application.patch("/tasks/{task_id}/toggle", response_model=TaskRead)
    def toggle_task(task_id: int, db: DatabaseSession):
        statement = (
            update(Task)
            .where(Task.id == task_id)
            .values(completed=~Task.completed)
            .returning(Task)
        )
        row = get_existing_task(db.scalar(statement))
        db.commit()
        return row

    @application.delete("/tasks/{task_id}", status_code=204)
    def delete_task(task_id: int, db: DatabaseSession):
        removed_id = db.scalar(delete(Task).where(Task.id == task_id).returning(Task.id))
        if removed_id is None:
            raise HTTPException(status_code=404, detail="Task not found")
        db.commit()
        return Response(status_code=204)

    return application


app = create_app()
