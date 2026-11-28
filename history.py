import json
from datetime import datetime
from pathlib import Path
from uuid import uuid4

from sqlalchemy import (
    DateTime,
    ForeignKey,
    Integer,
    String,
    Text,
    create_engine,
    delete,
    func,
    select,
)
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column, relationship, sessionmaker

DEFAULT_DB_PATH = Path(__file__).with_name("history.db")
LEGACY_FILE = Path(__file__).with_name("history.json")
MAX_ENTRIES = 50

DB_PATH = DEFAULT_DB_PATH
_engine = None
_Session = None


class Base(DeclarativeBase):
    pass


class HistoryEntry(Base):
    __tablename__ = "history_entries"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    entry_id: Mapped[str] = mapped_column(String(32), unique=True, index=True)
    filename: Mapped[str] = mapped_column(String(512))
    created_at: Mapped[datetime] = mapped_column(DateTime, index=True)
    sections: Mapped[list["HistorySection"]] = relationship(
        back_populates="entry",
        cascade="all, delete-orphan",
        order_by="HistorySection.position",
    )


class HistorySection(Base):
    __tablename__ = "history_sections"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    entry_pk: Mapped[int] = mapped_column(
        ForeignKey("history_entries.id", ondelete="CASCADE"), index=True
    )
    position: Mapped[int] = mapped_column(Integer)
    title: Mapped[str] = mapped_column(String(255))
    values_json: Mapped[str] = mapped_column(Text, default="{}")
    rows_json: Mapped[str] = mapped_column(Text, default="[]")
    raw: Mapped[str | None] = mapped_column(Text, nullable=True)
    kind: Mapped[str | None] = mapped_column(String(16), nullable=True)
    entry: Mapped[HistoryEntry] = relationship(back_populates="sections")


def init_db(path=None, legacy_path=None, migrate=True) -> None:
    global DB_PATH, _engine, _Session
    DB_PATH = Path(path) if path is not None else DEFAULT_DB_PATH
    _engine = create_engine(
        f"sqlite:///{DB_PATH.as_posix()}",
        connect_args={"check_same_thread": False},
        future=True,
    )
    _Session = sessionmaker(bind=_engine, expire_on_commit=False, future=True)
    Base.metadata.create_all(_engine)
    if migrate:
        _migrate_legacy(legacy_path)


def _session():
    if _Session is None:
        init_db()
    return _Session()


def _normalize_metadata(metadata) -> list:
    if isinstance(metadata, dict):
        return [{"title": "Metadata", "values": metadata}]
    return metadata or []


def _parse_time(value):
    if not value:
        return None
    try:
        return datetime.strptime(value, "%Y-%m-%d %H:%M:%S")
    except (TypeError, ValueError):
        return None


def _add_entry(session, filename, metadata, entry_id=None, created=None):
    entry = HistoryEntry(
        entry_id=entry_id or uuid4().hex,
        filename=filename,
        created_at=created or datetime.now(),
    )
    for position, section in enumerate(_normalize_metadata(metadata)):
        entry.sections.append(
            HistorySection(
                position=position,
                title=section.get("title", "Metadata"),
                values_json=json.dumps(section.get("values") or {}, ensure_ascii=False),
                rows_json=json.dumps(section.get("rows") or [], ensure_ascii=False),
                raw=section.get("raw"),
                kind=section.get("kind"),
            )
        )
    session.add(entry)
    return entry


def _trim(session) -> None:
    ids = session.scalars(
        select(HistoryEntry.id).order_by(HistoryEntry.created_at.asc(), HistoryEntry.id.asc())
    ).all()
    for pk in ids[:-MAX_ENTRIES]:
        entry = session.get(HistoryEntry, pk)
        if entry is not None:
            session.delete(entry)


def add_history(filename: str, metadata: list) -> None:
    with _session() as session:
        _add_entry(session, filename, metadata)
        session.flush()
        _trim(session)
        session.commit()


def load_history() -> list:
    with _session() as session:
        entries = session.scalars(
            select(HistoryEntry).order_by(HistoryEntry.created_at.asc(), HistoryEntry.id.asc())
        ).all()
        return [_to_dict(entry) for entry in entries]


def _to_dict(entry: HistoryEntry) -> dict:
    return {
        "id": entry.entry_id,
        "time": entry.created_at.strftime("%Y-%m-%d %H:%M:%S"),
        "filename": entry.filename,
        "metadata": [
            {
                "title": section.title,
                "values": json.loads(section.values_json or "{}"),
                "rows": json.loads(section.rows_json or "[]"),
                "raw": section.raw,
                "kind": section.kind,
            }
            for section in entry.sections
        ],
    }


def remove_history(entry_id: str) -> None:
    with _session() as session:
        entry = session.scalar(select(HistoryEntry).where(HistoryEntry.entry_id == entry_id))
        if entry is not None:
            session.delete(entry)
            session.commit()


def clear_history() -> None:
    with _session() as session:
        session.execute(delete(HistorySection))
        session.execute(delete(HistoryEntry))
        session.commit()


def _migrate_legacy(legacy_path=None) -> None:
    path = Path(legacy_path) if legacy_path is not None else LEGACY_FILE
    if not path.exists():
        return
    try:
        items = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return
    if not isinstance(items, list):
        items = []
    with _session() as session:
        existing = session.scalar(select(func.count()).select_from(HistoryEntry)) or 0
        if existing == 0:
            for item in items:
                _add_entry(
                    session,
                    item.get("filename", "unknown"),
                    item.get("metadata") or [],
                    entry_id=item.get("id"),
                    created=_parse_time(item.get("time")),
                )
            session.commit()
    try:
        path.unlink()
    except OSError:
        pass
