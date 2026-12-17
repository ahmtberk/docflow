import os
from sqlalchemy import create_engine, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import sessionmaker

from app.models import User, Course, Document


DATABASE_URL = os.environ["DATABASE_URL"]

engine = create_engine(DATABASE_URL)

SessionLocal = sessionmaker(bind=engine)


def get_first_user():
    with SessionLocal() as session:
        statement = select(User).limit(1)

        user = session.scalar(statement)

        if user is None:
            return None

        return {
            "id": user.id,
            "email": user.email
        }


def create_user(email: str, password_hash: str):
    with SessionLocal() as session:
        user = User(
            email=email,
            password_hash=password_hash
        )

        session.add(user)

        try:
            session.commit()
            session.refresh(user)
        except IntegrityError:
            session.rollback()
            return None

        return {
            "id": user.id,
            "email": user.email
        }


def get_user_by_email(email: str):
    with SessionLocal() as session:
        statement = select(User).where(
            User.email == email
        )

        user = session.scalar(statement)

        if user is None:
            return None

        return {
            "id": user.id,
            "email": user.email,
            "password_hash": user.password_hash
        }


def create_course(name: str, user_id: int):
    with SessionLocal() as session:
        course = Course(
            name=name,
            user_id=user_id
        )

        session.add(course)
        session.commit()
        session.refresh(course)

        return {
            "id": course.id,
            "name": course.name,
            "user_id": course.user_id
        }


def get_courses(user_id: int):
    with SessionLocal() as session:
        statement = select(Course).where(
            Course.user_id == user_id
        )

        courses = session.scalars(statement).all()

        return [
            {
                "id": course.id,
                "name": course.name,
                "user_id": course.user_id
            }
            for course in courses
        ]


def course_exists(course_id: int, user_id: int):
    with SessionLocal() as session:
        statement = select(Course).where(
            Course.id == course_id,
            Course.user_id == user_id
        )

        course = session.scalar(statement)

        return course is not None


def create_document(title: str, filename: str, course_id: int):
    with SessionLocal() as session:
        document = Document(
            title=title,
            filename=filename,
            course_id=course_id
        )

        session.add(document)
        session.commit()
        session.refresh(document)

        return {
            "id": document.id,
            "title": document.title,
            "filename": document.filename,
            "course_id": document.course_id
        }


def get_documents(course_id: int):
    with SessionLocal() as session:
        statement = select(Document).where(
            Document.course_id == course_id
        )

        documents = session.scalars(statement).all()

        return [
            {
                "id": document.id,
                "title": document.title,
                "filename": document.filename,
                "course_id": document.course_id
            }
            for document in documents
        ]