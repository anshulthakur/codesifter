import argparse
import json
import os
import re
import networkx as nx
from tree_sitter_language_pack import get_parser
from tree_sitter import Node, Tree

def resolve_function_name(name: str, metadata: dict, file_hint: str = None) -> str | None:
    """
    Resolve a short function name to its fully-qualified name (file::func).
    - If file_hint is provided, pick matching file only.
    - If not found or ambiguous, return None.
    """
    lookup = metadata.get("lookup", {})
    matches = lookup.get(name, [])

    if not matches:
        return None

    if file_hint:
        for m in matches:
            if m.startswith(file_hint + "::"):
                return m
        return None  # Not found in specified file

    if len(matches) == 1:
        return matches[0]

    return None  # Ambiguous without file hint


def load_repo_graph(json_path="metadata.json"):
    with open(json_path, "r") as f:
        metadata_all = json.load(f)

    print(f"Loaded metadata from {json_path}")
    lookup = metadata_all.get("lookup", {})
    defined = metadata_all.get("defined_mappings", {})
    third_party = metadata_all.get("third_party_mappings", {})

    def get_label(fn_id):
        return fn_id.split("::")[-1]

    G = nx.DiGraph()
    for fn_id, meta in defined.items():
        G.add_node(fn_id, label=get_label(fn_id), **meta)

    for fn_id, meta in third_party.items():
        G.add_node(fn_id, label=fn_id, **meta)  # no prefix for third-party

    for fn_id, meta in defined.items():
        for callee in meta.get("calls", []):
            if not G.has_node(callee):
                # allow dangling third-party edges
                G.add_node(callee, label=get_label(callee))
            G.add_edge(fn_id, callee)

    G.graph["lookup"] = lookup
    return G, metadata_all

def get_function_metadata(G, fn_id: str, metadata: dict = None, file_hint: str = None) -> dict | None:
    """
    Returns the metadata for a given function ID.
    - If fn_id is short, attempts to resolve via metadata["lookup"].
    """
    print("get_function_metadata")

    resolved_id = fn_id

    if "::" not in fn_id:
        if not metadata:
            print("[Missing metadata for lookup resolution]")
            return None
        resolved_id = resolve_function_name(fn_id, metadata, file_hint=file_hint)

    if not resolved_id:
        print(f"[Function not found or ambiguous: {fn_id}]")
        return None

    if resolved_id in G.nodes:
        return G.nodes[resolved_id]

    # fallback (if not loaded into graph, but present in metadata)
    meta_lookup = metadata.get("defined_mappings", {})
    return meta_lookup.get(resolved_id)


def get_contextual_neighbors(G, fn_id, metadata = None, depth=2, file_hint=None):
    """
    Returns all nodes within ±depth hops from fn_id (bidirectional).
    """
    print("get_contextual_neighbors")
    resolved_id = fn_id

    if "::" not in fn_id:  # short name
        resolved_id = resolve_function_name(fn_id, metadata, file_hint=file_hint)

    if not resolved_id:
        print("[Function not found or ambiguous]")
        return
    
    if resolved_id not in G:
        return []
    
    visited = {resolved_id}
    frontier = {resolved_id}

    for _ in range(depth):
        next_frontier = set()
        for node in frontier:
            next_frontier.update(set(G.successors(node)))
            next_frontier.update(set(G.predecessors(node)))
        next_frontier -= visited
        visited.update(next_frontier)
        frontier = next_frontier

    visited.remove(resolved_id)
    return list(visited)

def search_functions_by_pattern(G, pattern):
    """
    Regex search on function IDs or names.
    Returns: list of matching node IDs.
    """
    regex = re.compile(pattern)
    matches = []
    for node in G.nodes:
        label = G.nodes[node].get("label", node.split("::")[-1])
        if regex.search(node) or regex.search(label):
            matches.append(node)
    return matches

def summarize_module_hierarchy(G):
    """
    Groups functions by the file/module they are defined in.
    Returns: dict[file → list of func_ids]
    """
    from collections import defaultdict
    module_map = defaultdict(list)
    for node in G.nodes:
        file = G.nodes[node].get("defined_in", "<unknown>")
        module_map[file].append(node)
    return dict(module_map)

def lookaround_source_snippet(fn_id, G, metadata = None, context_lines=0, repo_path="", file_hint=None):
    print("lookaround_source_snippet")
    resolved_id = fn_id

    if "::" not in fn_id:  # short name
        resolved_id = resolve_function_name(fn_id, metadata, file_hint=file_hint)

    if not resolved_id:
        print("[Function not found or ambiguous]")
        return
    
    meta = G.nodes.get(resolved_id)
    if not meta:
        return "[Function not found]"

    filepath = meta.get("defined_in")
    if len(repo_path) > 0:
        filepath = os.path.join(repo_path, filepath)

    if not filepath or not os.path.exists(filepath):
        return f"[Source file missing: {filepath}]"

    try:
        func_name = resolved_id.split("::")[-1]
        with open(filepath, "r", encoding="utf-8", errors="ignore") as f:
            lines = f.readlines()

        for i, line in enumerate(lines):
            if re.search(rf"\b{re.escape(func_name)}\b", line):
                start = max(i - context_lines, 0)
                end = min(i + context_lines + 1, len(lines))
                return "".join(lines[start:end])
        return "[Function not located in source]"
    except Exception as e:
        return f"[Error reading source: {str(e)}]"

def get_function_name_from_definition_c(node):
    for child in node.children:
        # Skip storage modifiers (static, inline, extern, etc.)
        if child.type == "declaration_specifiers":
            continue
        # Dig through pointer wrapping
        if child.type == "pointer_declarator":
            child = child.children[1]
        
        # Match function_declarator and extract relevant pieces
        if child.type == "function_declarator":
            for grandchild in child.children:
                if grandchild.type == "identifier":
                    return grandchild.text.decode()
    return None

def get_function_name_from_definition_py(node):
    for child in node.children:
        if child.type == "identifier" and node.child_by_field_name("name") == child:
            return child.text.decode()
    return None


LANGUAGE_HANDLERS = {
    "c": {
        "func_def_type": "function_definition",
        "body_type": "compound_statement",
        "call_type": "call_expression",
        "name_extractor": get_function_name_from_definition_c,
    },
    "python": {
        "func_def_type": "function_definition",
        "body_type": "block",
        "call_type": "call",
        "name_extractor": get_function_name_from_definition_py,
    }
    # Add more languages here
}


def fetch_source_snippet(fn_id, G, metadata = None, repo_path="", file_hint=None):
    print("fetch_source_snippet")
    ext_map = {".c": "c", ".cpp": "cpp", ".py": "python"}
    supported_languages = [".c", ".cpp", ".py"]
    resolved_id = fn_id

    if "::" not in fn_id:  # short name
        resolved_id = resolve_function_name(fn_id, metadata, file_hint=file_hint)

    if not resolved_id:
        print("[Function not found or ambiguous]")
        return
    
    meta = G.nodes.get(resolved_id)
    if not meta:
        return "[Function not found]"

    func_name = resolved_id.split("::")[-1]
    filepath = meta.get("defined_in")
    if len(repo_path) > 0:
        filepath = os.path.join(repo_path, filepath)

    if not filepath or not os.path.exists(filepath):
        return f"[Source file missing: {filepath}]"

    if os.path.splitext(filepath)[-1] in ext_map:
        lang = ext_map.get(os.path.splitext(filepath)[-1])
    else:
        print("[Language not supported]")
        return
    parser = get_parser(lang)

    def find_source_block(node):
        if node.type == "function_definition":
            handler = LANGUAGE_HANDLERS.get(lang) 
            name = handler['name_extractor'](node)
            if name is not None and name == func_name:
                #print("Found function declaration. Get source.")
                return node.text.decode()
        for child in node.children:
            source = find_source_block(child)
            if source is not None:
                return source
        return None
    
    try:
        with open(filepath, "r", encoding="utf-8", errors="ignore") as f:
            code = f.read()
        tree = parser.parse(code.encode("utf8"))
        return(find_source_block(tree.root_node))

    except Exception as e:
        return f"[Error reading source: {str(e)}]"


def main():
    parser = argparse.ArgumentParser(description="Repository Oracle CLI")
    parser.add_argument("command", choices=["meta", "neighbors", "search", "modules", "snippet"],
                        help="Operation to perform")
    parser.add_argument("--fn", help="Function ID (e.g., file.c::function_name)")
    parser.add_argument("--pattern", help="Regex pattern to search")
    parser.add_argument("--depth", type=int, default=2, help="Depth for neighborhood traversal")
    parser.add_argument("--json", default="metadata.json", help="Path to Oracle JSON")
    parser.add_argument("--context", type=int, default=5, help="Lines of context in snippet")
    parser.add_argument("--prefix", type=str, default="", help="Prefix path to find the repo")
    args = parser.parse_args()

    G, _ = load_repo_graph(args.json)

    
    if args.command == "meta" and args.fn:
        result = get_function_metadata(G, args.fn)
        print(json.dumps(result, indent=2) if result else "[Function not found]")

    elif args.command == "neighbors" and args.fn:
        neighbors = get_contextual_neighbors(G, args.fn, args.depth)
        print(json.dumps(neighbors, indent=2))

    elif args.command == "search" and args.pattern:
        matches = search_functions_by_pattern(G, args.pattern)
        print(json.dumps(matches, indent=2))

    elif args.command == "modules":
        modmap = summarize_module_hierarchy(G)
        print(json.dumps(modmap, indent=2))

    elif args.command == "snippet" and args.fn:
        snippet = fetch_source_snippet(args.fn, G, context_lines=args.context, repo_path=args.prefix)
        print(snippet)

    else:
        parser.print_help()

if __name__ == "__main__":
    main()
