from gnango_db.env_template import run
from marketing.infrastructure.tables import Table
from sqlmodel import SQLModel

# service tables + the shared outbox/inbox tables (gnango_messaging, default metadata)
run([Table.metadata, SQLModel.metadata])  # type: ignore[arg-type]
