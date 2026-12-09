#!/usr/bin/env python3
"""
Validation script for Book of Mormon Knowledge Graph data.
Use this to check your JSON additions before submitting a pull request.
"""

import json
import os
import re
import sys
from collections import Counter, defaultdict

VERSE_COUNTS_FILE = os.path.join(os.path.dirname(os.path.abspath(__file__)), 'scripture-verse-counts.json')

NODE_TYPES = {'person', 'group', 'place', 'event'}
ACTORS = {'person', 'group'}

# Allowed (from types, to types) for each relationship. Edges read as a sentence:
#   "<from> <label> <to>", e.g. "Nephi1 taught_by Lehi1" means Lehi1 taught Nephi1.
RELATIONSHIPS = {
    'parent_of':     ({'person'}, {'person'}),
    'sibling_of':    ({'person'}, {'person'}),
    'spouse_of':     ({'person'}, {'person'}),
    'ancestor_of':   ({'person'}, {'person'}),
    'named_after':   ({'person'}, {'person', 'place'}),
    'member_of':     (ACTORS, {'group'}),
    'founded':       ({'person'}, {'group'}),
    'allied_with':   (ACTORS, ACTORS),
    'opposed_by':    (ACTORS, ACTORS),
    'taught_by':     (ACTORS, {'person'}),
    'converted':     ({'person'}, ACTORS),
    'prophesied_by': ({'event'}, ACTORS),
    'involved_in':   (ACTORS, {'event'}),
    'occurred_at':   ({'event'}, {'place'}),
    'resided_in':    (ACTORS, {'place'}),
}

# Relationships where A->B and B->A mean the same thing
SYMMETRIC = {'sibling_of', 'spouse_of', 'allied_with'}

REFERENCE_PATTERN = re.compile(r'^(.+?) (\d+):(\d+)(?:[-–](\d+))?$')


def load_verse_counts():
    """Load the number of verses in each chapter, keyed by book name."""
    with open(VERSE_COUNTS_FILE, 'r', encoding='utf-8') as f:
        return json.load(f)


def check_reference(ref, verse_counts):
    """Return an error message if the reference is not a real verse, otherwise None."""
    if not isinstance(ref, str):
        return f"Invalid reference format '{ref}'"
    match = REFERENCE_PATTERN.match(ref)
    if not match:
        return f"Invalid reference format '{ref}' (expected 'Book Chapter:Verse')"
    book, chapter, verse, end_verse = match.groups()
    if book not in verse_counts:
        return f"Unknown book in '{ref}'"
    chapters = verse_counts[book]
    chapter = int(chapter)
    if not 1 <= chapter <= len(chapters):
        return f"'{ref}': {book} has {len(chapters)} chapters"
    last_verse = chapters[chapter - 1]
    for v in filter(None, (verse, end_verse)):
        if not 1 <= int(v) <= last_verse:
            return f"'{ref}': {book} {chapter} has {last_verse} verses"
    if end_verse and int(end_verse) <= int(verse):
        return f"'{ref}': verse range must ascend"
    return None


def validate_knowledge_graph(filename='knowledge-graph.json'):
    """Validate the knowledge graph JSON file."""
    print(f"🔍 Validating {filename}...")

    try:
        with open(filename, 'r', encoding='utf-8') as f:
            data = json.load(f)
    except FileNotFoundError:
        print(f"❌ Error: {filename} not found")
        return False
    except json.JSONDecodeError as e:
        print(f"❌ JSON Error: {e}")
        return False

    print("✅ JSON is valid")

    # Check required structure
    if 'nodes' not in data or 'edges' not in data:
        print("❌ Error: Missing 'nodes' or 'edges' arrays")
        return False

    nodes = data['nodes']
    edges = data['edges']
    verse_counts = load_verse_counts()

    print(f"📊 Found {len(nodes)} nodes and {len(edges)} edges")

    # Validate nodes
    node_types = {}
    node_issues = []

    for i, node in enumerate(nodes):
        # Check required fields
        if 'id' not in node:
            node_issues.append(f"Node {i}: Missing 'id' field")
            continue

        node_id = node['id']

        # Check for duplicate IDs
        if node_id in node_types:
            node_issues.append(f"Node {i}: Duplicate ID '{node_id}'")
        node_types[node_id] = node.get('type')

        # Check required fields
        for field in ['label', 'type', 'references']:
            if field not in node:
                node_issues.append(f"Node '{node_id}': Missing '{field}' field")

        # Check type values
        if 'type' in node and node['type'] not in NODE_TYPES:
            node_issues.append(f"Node '{node_id}': Invalid type '{node['type']}'")

        # Check optional fields
        if 'description' in node and not isinstance(node['description'], str):
            node_issues.append(f"Node '{node_id}': 'description' must be a string")

        # Check references
        if 'references' in node:
            if not isinstance(node['references'], list):
                node_issues.append(f"Node '{node_id}': References must be a list")
            elif not node['references']:
                node_issues.append(f"Node '{node_id}': References must not be empty")
            else:
                for ref in node['references']:
                    error = check_reference(ref, verse_counts)
                    if error:
                        node_issues.append(f"Node '{node_id}': {error}")

    # Validate edges
    edge_issues = []
    relationship_types = defaultdict(int)
    seen_edges = Counter()
    connected = set()

    for i, edge in enumerate(edges):
        # Check required fields
        missing = [field for field in ['from', 'to', 'label', 'references'] if field not in edge]
        for field in missing:
            edge_issues.append(f"Edge {i}: Missing '{field}' field")
        if 'from' not in edge or 'to' not in edge or 'label' not in edge:
            continue

        from_id, to_id, label = edge['from'], edge['to'], edge['label']
        name = f"Edge {i} ({from_id} -{label}-> {to_id})"
        relationship_types[label] += 1
        connected.update((from_id, to_id))

        # Check if referenced nodes exist
        if from_id not in node_types:
            edge_issues.append(f"{name}: Source node '{from_id}' not found")
        if to_id not in node_types:
            edge_issues.append(f"{name}: Target node '{to_id}' not found")
        if from_id == to_id:
            edge_issues.append(f"{name}: Edge points to itself")

        # Check relationship type and the node types at each end
        if label not in RELATIONSHIPS:
            edge_issues.append(f"{name}: Unknown relationship type '{label}'")
        elif from_id in node_types and to_id in node_types:
            from_allowed, to_allowed = RELATIONSHIPS[label]
            if node_types[from_id] not in from_allowed or node_types[to_id] not in to_allowed:
                edge_issues.append(
                    f"{name}: '{label}' goes from {'/'.join(sorted(from_allowed))} "
                    f"to {'/'.join(sorted(to_allowed))}, not {node_types[from_id]} to {node_types[to_id]}")

        # Check for duplicates (in either direction for symmetric relationships)
        key = (frozenset((from_id, to_id)), label) if label in SYMMETRIC else (from_id, to_id, label)
        seen_edges[key] += 1
        if seen_edges[key] == 2:
            edge_issues.append(f"{name}: Duplicate edge")

        # Check references
        if 'references' in edge:
            if not isinstance(edge['references'], list):
                edge_issues.append(f"{name}: References must be a list")
            elif not edge['references']:
                edge_issues.append(f"{name}: References must not be empty")
            else:
                for ref in edge['references']:
                    error = check_reference(ref, verse_counts)
                    if error:
                        edge_issues.append(f"{name}: {error}")

    # Report issues
    all_issues = node_issues + edge_issues

    if all_issues:
        print(f"\n❌ Found {len(all_issues)} issues:")
        for issue in all_issues:
            print(f"  • {issue}")
        return False
    else:
        print("✅ All nodes, edges, and references are valid")

    # Nodes with no edges are allowed but usually mean a relationship is missing
    orphans = [node_id for node_id in node_types if node_id not in connected]
    if orphans:
        print(f"\n⚠️  {len(orphans)} nodes have no relationships: {', '.join(orphans)}")

    # Show statistics
    print(f"\n📈 Relationship Types:")
    for rel_type, count in sorted(relationship_types.items()):
        print(f"  • {rel_type}: {count}")

    print(f"\n👥 Node Types:")
    for node_type, count in sorted(Counter(node_types.values()).items(), key=lambda x: str(x[0])):
        print(f"  • {node_type}: {count}")

    print(f"\n✅ Validation complete! Your knowledge graph is ready for submission.")
    return True

if __name__ == '__main__':
    if len(sys.argv) > 1:
        filename = sys.argv[1]
    else:
        filename = 'knowledge-graph.json'

    if not validate_knowledge_graph(filename):
        sys.exit(1)
