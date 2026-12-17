from typing import Annotated

from fastapi import APIRouter, HTTPException, Path
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError

from app.auth import DB, Account
from app.models import Course, Document

router = APIRouter(tags=["Courses"])
ID = Annotated[int, Path(gt=0, le=2147483647)]


class CourseInput(BaseModel):
    model_config = ConfigDict(str_strip_whitespace=True, extra="forbid")
    name: str = Field(min_length=1, max_length=255)


class CourseResponse(BaseModel):
    id: int
    name: str
    user_id: int


def owned_course(course_id: int, user: Account, db: DB) -> Course:
    course = db.scalar(
        select(Course).where(Course.id == course_id, Course.user_id == user.id)
    )
    if course is None:
        raise HTTPException(404, "Course not found")
    return course


@router.post("/courses", status_code=201, response_model=CourseResponse)
def add_course(data: CourseInput, user: Account, db: DB):
    course = Course(name=data.name, user_id=user.id)
    db.add(course)
    db.commit()
    return course


@router.get("/courses", response_model=list[CourseResponse])
def list_courses(user: Account, db: DB):
    return db.scalars(
        select(Course).where(Course.user_id == user.id).order_by(Course.id.desc())
    ).all()


@router.patch("/courses/{course_id}", response_model=CourseResponse)
def edit_course(course_id: ID, data: CourseInput, user: Account, db: DB):
    course = owned_course(course_id, user, db)
    course.name = data.name
    db.commit()
    return course


@router.delete("/courses/{course_id}", status_code=204)
def delete_course(course_id: ID, user: Account, db: DB):
    course = owned_course(course_id, user, db)
    conflict = HTTPException(409, "Remove the documents first")
    if db.scalar(select(Document.id).where(Document.course_id == course.id).limit(1)):
        raise conflict
    db.delete(course)
    try:
        db.commit()
    except IntegrityError:
        db.rollback()
        raise conflict from None
