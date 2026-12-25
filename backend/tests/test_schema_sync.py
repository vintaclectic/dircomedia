import enum

import pytest
from sqlalchemy import JSON, Boolean, Column, Enum, Integer, MetaData, String, Table, create_engine, inspect

from app.schema_sync import add_missing_columns


class Colour(enum.Enum):
    red = "r"


def _db():
    engine = create_engine("sqlite://")
    old = MetaData()
    Table("t", old, Column("id", Integer, primary_key=True))
    old.create_all(engine)
    with engine.begin() as conn:
        conn.exec_driver_sql("INSERT INTO t (id) VALUES (1)")
    return engine


def _model(*columns):
    new = MetaData()
    Table("t", new, Column("id", Integer, primary_key=True), *columns)
    return new


def test_adds_columns_with_defaults_and_indexes():
    engine = _db()
    model = _model(
        Column("note", String(20)),
        Column("flag", Boolean, nullable=False, default=False),
        Column("name", String(20), nullable=False, default="it's"),
        Column("colour", Enum(Colour), nullable=False, default=Colour.red),
        Column("extra", JSON, nullable=False, server_default="[]"),
        Column("key", String(20), unique=True, index=True),
    )
    with engine.begin() as conn:
        assert len(add_missing_columns(conn, model)) == 6
        row = conn.execute(model.tables["t"].select()).one()
        assert (row.note, row.flag, row.name, row.colour, row.extra) == (None, False, "it's", Colour.red, [])
        assert any(i["unique"] for i in inspect(conn).get_indexes("t"))
        assert add_missing_columns(conn, model) == []


@pytest.mark.parametrize("column", [
    Column("must", String, nullable=False),
    Column("only", String, unique=True),
])
def test_refuses_what_needs_a_migration_and_changes_nothing(column):
    engine = _db()
    with engine.begin() as conn:
        with pytest.raises(RuntimeError):
            add_missing_columns(conn, _model(Column("fine", String), column))
        assert [c["name"] for c in inspect(conn).get_columns("t")] == ["id"]
