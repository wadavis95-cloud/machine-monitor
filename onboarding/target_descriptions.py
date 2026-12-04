"""Meanings of the target records and their user-mappable fields."""

KINDS = {
    "machine": "One identifiable piece of equipment.",
    "work": "One job requested or carried out on a machine.",
    "part": "One item tracked in the parts inventory.",
    "schedule": "A planned maintenance task and what makes it due.",
    "reading": "One observed quantity for a machine at a given time.",
}

FIELDS = {
    "machine": {
        "id": "The identifier the source uses for this machine.",
        "name": "The name people use for this machine.",
        "location": "Where the machine is installed.",
        "parent": "The identifier of the larger machine this machine belongs to.",
        "usage_counters": "Named totals measuring how much this machine has been used.",
    },
    "work": {
        "id": "The identifier of this particular job.",
        "machine": "The identifier of the machine the job concerns.",
        "type": "The category of work being done.",
        "status": "Whether the job is open or closed.",
        "summary": "A short description of what the job involves.",
        "opened": "When the job was opened.",
        "closed": "When the job was closed.",
        "people": "The people associated with the job.",
        "parts": "The parts associated with the job.",
        "codes": "Named classifications recorded as codes for this job.",
    },
    "part": {
        "id": "The identifier of the inventory item.",
        "name": "The name of the part.",
        "unit": "The unit used to count or measure stock.",
        "stock": "The quantity of the part on hand.",
        "lead_time": "How long it takes to obtain the part.",
        "cost": "The monetary cost recorded for the part.",
    },
    "schedule": {
        "machine": "The identifier of the machine the task is planned for.",
        "task": "The maintenance activity to perform.",
        "due_date": "When the planned task is due.",
        "interval": "How often the task repeats.",
        "usage_trigger": "A machine usage counter and the amount that makes the task due.",
    },
    "reading": {
        "machine": "The identifier of the machine being observed.",
        "measurement": "The name of the quantity being observed.",
        "value": "The numeric result of the observation.",
        "time": "When the observation was made.",
        "unit": "The unit in which the result was measured.",
    },
}

EXAMPLE = (
    "Invented mapping example for a machine: pedestal_bay, documented as "
    '"the alcove where the equipment is installed", maps to location.'
)
