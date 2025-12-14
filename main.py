from __future__ import annotations

from datetime import datetime, date, timezone
from typing import Optional, Dict, Any

from fastapi import FastAPI, HTTPException, status, Response, Request
from fastapi.responses import JSONResponse
from pydantic import BaseModel, Field, field_validator, ConfigDict


app = FastAPI(title="TODO CRUD API (In-Memory)")


# =========================
# In-memory store
# =========================
todos_db: Dict[int, Dict[str, Any]] = {}
next_id = 1


# =========================
# Models
# =========================
class TodoBase(BaseModel):
    title: str = Field(..., max_length=100)
    description: Optional[str] = Field(None, max_length=500)
    due_date: Optional[datetime] = None
    priority: int = Field(default=3, ge=1, le=5)
    completed: bool = False

    model_config = ConfigDict(extra="forbid")  # extra fields reject

    @field_validator("title")
    @classmethod
    def validate_title(cls, v: str) -> str:
        if v is None:
            raise ValueError("title is required")
        trimmed = v.strip()
        if not trimmed:
            raise ValueError("title must be non-empty")
        return trimmed

    @field_validator("due_date")
    @classmethod
    def validate_due_date_not_past(cls, v: Optional[datetime]) -> Optional[datetime]:
        if v is None:
            return v

        # Compare by date so "today anytime" is allowed
        # Normalize timezone-naive as local-ish: treat as provided; compare date()
        today = date.today()
        if v.date() < today:
            # This is "manual" business rule -> 400 requested in assignment
            # But pydantic validator raises 422 by default. We'll also re-check in route for 400.
            return v
        return v


class TodoCreate(TodoBase):
    # completed optional on create? assignment says default false; keep it allowed but defaulted.
    pass


class TodoReplace(TodoBase):
    # For PUT: full replacement, all fields required except optional ones remain optional by model definition.
    pass


class TodoPatch(BaseModel):
    title: Optional[str] = Field(None, max_length=100)
    description: Optional[str] = Field(None, max_length=500)
    due_date: Optional[datetime] = None
    priority: Optional[int] = Field(None, ge=1, le=5)
    completed: Optional[bool] = None

    model_config = ConfigDict(extra="forbid")

    @field_validator("title")
    @classmethod
    def validate_title_if_present(cls, v: Optional[str]) -> Optional[str]:
        if v is None:
            return v
        trimmed = v.strip()
        if not trimmed:
            raise ValueError("title must be non-empty")
        return trimmed


class TodoOut(TodoBase):
    id: int


# =========================
# Helpers
# =========================
def ensure_due_date_not_past(d: Optional[datetime]) -> None:
    """Manual validation -> return 400 with meaningful message."""
    if d is None:
        return
    if d.date() < date.today():
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="due_date must be today or in the future",
        )


def get_todo_or_404(todo_id: int) -> Dict[str, Any]:
    todo = todos_db.get(todo_id)
    if not todo:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Todo with id={todo_id} not found",
        )
    return todo


# =========================
# Global 500 handler (simple JSON)
# =========================
@app.exception_handler(Exception)
async def global_exception_handler(request: Request, exc: Exception):
    # Don't leak internal error details
    return JSONResponse(
        status_code=500,
        content={"error": "Internal Server Error"},
    )


# =========================
# Endpoints
# =========================
@app.get("/")
def health():
    return {"message": "✅ TODO API is running"}


@app.post("/todos", response_model=TodoOut, status_code=status.HTTP_201_CREATED)
def create_todo(payload: TodoCreate):
    global next_id

    # manual business rule 400
    ensure_due_date_not_past(payload.due_date)

    todo_id = next_id
    next_id += 1

    todo = {
        "id": todo_id,
        "title": payload.title,
        "description": payload.description,
        "due_date": payload.due_date,
        "priority": payload.priority,
        "completed": payload.completed,
    }
    todos_db[todo_id] = todo
    return todo


@app.get("/todos", response_model=list[TodoOut])
def list_todos():
    # return all in id order
    return [todos_db[k] for k in sorted(todos_db.keys())]


@app.get("/todos/{todo_id}", response_model=TodoOut)
def get_todo(todo_id: int):
    return get_todo_or_404(todo_id)


@app.put("/todos/{todo_id}", response_model=TodoOut)
def replace_todo(todo_id: int, payload: TodoReplace):
    # 404 if not found
    _ = get_todo_or_404(todo_id)

    # manual business rule 400
    ensure_due_date_not_past(payload.due_date)

    todo = {
        "id": todo_id,
        "title": payload.title,
        "description": payload.description,
        "due_date": payload.due_date,
        "priority": payload.priority,
        "completed": payload.completed,
    }
    todos_db[todo_id] = todo
    return todo


@app.patch("/todos/{todo_id}", response_model=TodoOut)
def patch_todo(todo_id: int, payload: TodoPatch):
    todo = get_todo_or_404(todo_id)

    # If due_date is provided in patch -> validate 400
    if payload.due_date is not None:
        ensure_due_date_not_past(payload.due_date)

    update_data = payload.model_dump(exclude_unset=True)

    # if title present it already trimmed by validator
    todo.update(update_data)
    todos_db[todo_id] = todo
    return todo


@app.delete("/todos/{todo_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_todo(todo_id: int):
    _ = get_todo_or_404(todo_id)
    del todos_db[todo_id]
    return Response(status_code=status.HTTP_204_NO_CONTENT)


@app.patch("/todos/{todo_id}/toggle", response_model=TodoOut)
def toggle_completed(todo_id: int):
    todo = get_todo_or_404(todo_id)
    todo["completed"] = not bool(todo.get("completed", False))
    todos_db[todo_id] = todo
    return todo