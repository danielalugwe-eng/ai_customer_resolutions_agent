"""The stand-in server plus one test-only command, so OA-07 can be set up.

    age REFERENCE DAYS    move a whole order and its history back in time

It edits the temporary SQLite database only. The application has no such feature.
"""

from datetime import timedelta

from qa.session_005 import serve_standin
from sqlalchemy import select
from sqlalchemy.orm import Session

from retail.models import FulfilmentEvent, Order, SimulationEvent

run_command = serve_standin.handle


def handle(engine, line: str) -> dict:
    words = line.split()
    if words[0].lower() != "age":
        return run_command(engine, line)
    shift = timedelta(days=int(words[2]))
    with Session(engine) as db, db.begin():
        order = db.scalars(select(Order).where(Order.reference == words[1].upper())).one()
        order.created_at -= shift
        for model in (FulfilmentEvent, SimulationEvent):
            for event in db.scalars(select(model).where(model.order_id == order.id)):
                event.occurred_at -= shift
                last = event.occurred_at
        return {"order": order.reference, "state": order.status, "last_event": last.isoformat()}


if __name__ == "__main__":
    serve_standin.handle = handle
    serve_standin.main()
