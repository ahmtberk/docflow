from pathlib import Path
from uuid import uuid4

from fastapi import FastAPI, UploadFile, File, HTTPException
from pydantic import BaseModel

from app.database import (
    get_first_user,
    create_user,
    get_user_by_email,
    create_course,
    get_courses,
    course_exists,
    create_document,
    get_documents
)

from app.security import (
    hash_password,
    verify_password
)


app = FastAPI()


UPLOAD_DIR = Path("uploads")
UPLOAD_DIR.mkdir(exist_ok=True)


class RegisterRequest(BaseModel):
    email: str
    password: str


class LoginRequest(BaseModel):
    email: str
    password: str


class CourseCreate(BaseModel):
    name: str


@app.get("/health")
def health_check():
    return {
        "status": "ok"
    }


@app.get("/users/first")
def first_user():
    return get_first_user()


@app.post("/register", status_code=201)
def register(data: RegisterRequest):
    hashed_password = hash_password(data.password)

    user = create_user(
        email=data.email,
        password_hash=hashed_password
    )

    if user is None:
        raise HTTPException(
            status_code=409,
            detail="Email already registered"
        )

    return user


@app.post("/login")
def login(data: LoginRequest):
    user = get_user_by_email(data.email)

    if user is None:
        raise HTTPException(
            status_code=401,
            detail="Invalid email or password"
        )

    password_is_correct = verify_password(
        data.password,
        user["password_hash"]
    )

    if not password_is_correct:
        raise HTTPException(
            status_code=401,
            detail="Invalid email or password"
        )

    return {
        "id": user["id"],
        "email": user["email"]
    }


@app.post("/courses")
def add_course(course: CourseCreate):
    return create_course(
        name=course.name,
        user_id=1
    )


@app.get("/courses")
def list_courses():
    return get_courses(
        user_id=1
    )


@app.post("/courses/{course_id}/documents")
async def upload_document(
    course_id: int,
    file: UploadFile = File(...)
):
    if not course_exists(
        course_id=course_id,
        user_id=1
    ):
        raise HTTPException(
            status_code=404,
            detail="Course not found"
        )

    original_filename = Path(
        file.filename or ""
    ).name

    if Path(original_filename).suffix.lower() != ".pdf":
        raise HTTPException(
            status_code=400,
            detail="Only PDF files are allowed"
        )

    course_directory = UPLOAD_DIR / str(course_id)

    course_directory.mkdir(
        parents=True,
        exist_ok=True
    )

    stored_filename = f"{uuid4().hex}.pdf"

    file_path = course_directory / stored_filename

    with file_path.open("wb") as output_file:
        while chunk := await file.read(1024 * 1024):
            output_file.write(chunk)

    title = Path(original_filename).stem

    return create_document(
        title=title,
        filename=str(file_path),
        course_id=course_id
    )


@app.get("/documents")
def list_documents(course_id: int):
    return get_documents(
        course_id=course_id
    )