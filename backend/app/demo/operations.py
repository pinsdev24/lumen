"""The GraphQL operations the frontend sends, read from its generated code.

The recorder asks the API with these exact documents, so the snapshot holds the exact
shapes the UI reads: a field added to a frontend query shows up in the next snapshot
without touching the recorder.
"""

import json
import re
from pathlib import Path

from graphql import (
    DocumentNode,
    FragmentDefinitionNode,
    FragmentSpreadNode,
    Node,
    OperationDefinitionNode,
    Visitor,
    parse,
    print_ast,
    visit,
)

# The keys of the `documents` map in the client preset's gql.ts are the source strings
# of every graphql(`...`) call, written as JSON string literals.
_SOURCE = re.compile(r'^\s*("(?:[^"\\]|\\.)*"):\s*(?:typeof\s+)?types\.', re.MULTILINE)


class _Spreads(Visitor):
    def __init__(self) -> None:
        super().__init__()
        self.names: set[str] = set()

    def enter_fragment_spread(self, node: FragmentSpreadNode, *_args: object) -> None:
        self.names.add(node.name.value)


def _spreads(node: Node) -> set[str]:
    visitor = _Spreads()
    visit(node, visitor)
    return visitor.names


def parse_operations(sources: list[str]) -> dict[str, str]:
    """Operation name -> the operation plus every fragment it uses, as one document."""
    document: DocumentNode = parse("\n".join(sources))
    fragments = {
        d.name.value: d for d in document.definitions if isinstance(d, FragmentDefinitionNode)
    }
    operations: dict[str, str] = {}
    for definition in document.definitions:
        if not isinstance(definition, OperationDefinitionNode) or definition.name is None:
            continue
        needed: list[str] = []
        pending = sorted(_spreads(definition))
        while pending:
            name = pending.pop()
            if name in needed:
                continue
            needed.append(name)
            pending.extend(sorted(_spreads(fragments[name])))
        parts = [print_ast(definition), *(print_ast(fragments[n]) for n in sorted(needed))]
        operations[definition.name.value] = "\n\n".join(parts)
    return operations


def load_operations(gql_ts: Path) -> dict[str, str]:
    sources = sorted({json.loads(m) for m in _SOURCE.findall(gql_ts.read_text(encoding="utf-8"))})
    if not sources:
        raise ValueError(f"No GraphQL documents found in {gql_ts}")
    return parse_operations(sources)
