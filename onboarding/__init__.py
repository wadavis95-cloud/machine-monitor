"""Convert in-memory tables with a reviewed JSON plan.

Tables map a table name to its ordered source rows. Each record recipe names its
table and kind, optional table steps, and field matches. A match binds a source
field (or list for combine) to a target and carries its steps and review decision.
See demo_plan.json for a complete plan.

validate_plan returns review findings even before approval. convert returns
records plus a report. Null means unknown. Source references are [table, row]
with rows numbered from one. Counts distinguish physical rows, distinct table
columns and individual cells. Reusing a lookup never adds another source row.
"""

from .converter import convert, validate_plan
from .schema import PlanError

__all__ = ["PlanError", "convert", "validate_plan"]
