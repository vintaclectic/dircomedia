"""Add the columns a model has and its table lacks.

``create_all`` only creates missing tables, so a new column on an existing table
deployed as healthy and then answered 500. This adds what can be added without
touching a row's meaning, and refuses (raises) what cannot, so the deploy rolls back.

Additive only: nothing is renamed, retyped or dropped. Run before a restart with
``python -m app.schema_sync``; the API also runs it at startup.
"""
import asyncio

from sqlalchemy import Column, inspect, literal, text
from sqlalchemy.schema import CreateColumn

from app.database import Base, engine


def _ddl(column, dialect) -> str:
    """The column definition for ALTER TABLE ... ADD COLUMN."""
    default = column.server_default.arg if column.server_default is not None else None
    if default is None and column.default is not None and column.default.is_scalar:
        # A Python-side default never reaches rows that already exist.
        rendered = literal(column.default.arg, type_=column.type).compile(
            dialect=dialect, compile_kwargs={"literal_binds": True}
        )
        default = text(str(rendered))
    if column.primary_key or (column.unique and not column.index):
        raise RuntimeError(f"{column.table.name}.{column.name}: a key or unique constraint needs a migration")
    if not column.nullable and default is None:
        raise RuntimeError(f"{column.table.name}.{column.name}: NOT NULL with no default for existing rows")
    plain = Column(column.name, column.type, nullable=column.nullable, server_default=default)
    return str(CreateColumn(plain).compile(dialect=dialect))


def add_missing_columns(conn, metadata=None) -> list[str]:
    """Sync-connection entry point (``conn.run_sync``). Returns ``table.column`` added."""
    metadata = Base.metadata if metadata is None else metadata
    inspector = inspect(conn)
    tables = set(inspector.get_table_names())
    missing = []
    for table in metadata.sorted_tables:
        if table.name in tables:
            have = {c["name"] for c in inspector.get_columns(table.name)}
            missing += [c for c in table.columns if c.name not in have]
    # Every definition is built before the first ALTER, so a refusal changes nothing.
    plan = [(c, _ddl(c, conn.dialect)) for c in missing]
    quote = conn.dialect.identifier_preparer.quote
    for column, ddl in plan:
        if hasattr(column.type, "create"):  # named enum types on PostgreSQL
            column.type.create(conn, checkfirst=True)
        conn.exec_driver_sql(f"ALTER TABLE {quote(column.table.name)} ADD COLUMN {ddl}")
        for index in column.table.indexes:
            if column.name in index.columns:
                index.create(conn, checkfirst=True)
    return [f"{c.table.name}.{c.name}" for c, _ in plan]


async def _main() -> None:
    import app.main  # noqa: F401  — registers every model the API serves

    async with engine.begin() as conn:
        added = await conn.run_sync(add_missing_columns)
    await engine.dispose()
    print(f"schema sync: added {', '.join(added) if added else 'nothing'}")


if __name__ == "__main__":
    asyncio.run(_main())
