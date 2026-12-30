"""Run migrations using the configured application connection."""
from alembic import context

connection = context.config.attributes.get("connection")
if connection is None:
    raise RuntimeError("Use the application's database initialization command.")

context.configure(connection=connection)
with context.begin_transaction():
    context.run_migrations()
