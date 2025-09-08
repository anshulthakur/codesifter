import os
import sys
import networkx as nx
from tree_sitter_language_pack import get_parser
from tree_sitter import Node, Tree
import json 
import re
from collections import defaultdict
from codesifter.utils import guess_extension_from_shebang

C_KEYWORDS = {"if", "while", "for", "switch", "return", "unlikely"}
PYTHON_KEYWORDS = {"if", "while", "for", "def", "return", "class", "try", "except", "with"}
call_dict = {}

def node_val(source_byte, node):
    return source_byte[node.start_byte:node.end_byte].decode('utf8')

def print_identifiers(node, file_bytes):
  print(f'Node :{node} Node type: {node.type}')
  if node.type == 'identifier':
    identifier = node_val(file_bytes, node)
    print('identifier', ":-", identifier )
  for child in node.children:
    print_identifiers(child, file_bytes)

def print_functions_c(file_bytes, tree):
    for child in tree.root_node.children:
        print_identifiers(child, file_bytes)


def update_callgraph(caller, callee=None, params=None, filename=None):
    global call_dict
    if filename:
        key = f"{filename}::{caller}"
    else:
        key = caller

    callee_key = None

    if key not in call_dict:
        call_dict[key] = {
            'func_name': caller,
            'args': params or "",
            'calls': [],
            'defined_in': filename,
        }

    if callee:
        # If callee is already defined somewhere, use that key if known
        if not callee_key:
            for k in call_dict:
                if k.endswith(f"::{callee}"):
                    callee_key = k
                    break

        # If still unresolved, record it as a third-party call
        if not callee_key:
            third_party = call_dict.setdefault("third_party", {})
            tp = third_party.setdefault(callee, {"called_by": []})
            if key not in tp["called_by"]:
                tp["called_by"].append(key)
        else:
            if callee_key not in call_dict[key]['calls']:
                call_dict[key]['calls'].append(callee_key)

    if params and call_dict[key]['args'] != params.strip():
        print(f"Warning: Update {key} params from {call_dict[key]['args'].strip()} to {params}")
        call_dict[key]['args'] = params.strip()

def list_source_files(root, supported_ext):
    for dirpath, _, filenames in os.walk(root):
        for fname in filenames:
            if any(fname.endswith(ext) for ext in supported_ext):
                yield os.path.join(dirpath, fname)

def get_function_name_from_definition(node):
    for child in node.children:
        if child.type == "pointer_declarator":
            child = child.children[1]  # skip the asterisk, go to the actual declarator
        if child.type == "function_declarator":
            for grandchild in child.children:
                if grandchild.type == "identifier":
                    return grandchild.text.decode()
    return None

def extract_c_callee(node: Node, src_bytes: bytes):
    """
    Extracts the callee name from a C 'call_expression' node.
    Assumes the function is an identifier (e.g., foo()).
    """
    fn_node = node.child_by_field_name("function")
    if fn_node and fn_node.type == "identifier":
        return src_bytes[fn_node.start_byte:fn_node.end_byte].decode().strip()
    return None

# Signature extractors
def get_function_signature_c(node: Node, src_bytes: bytes):
    name, params = None, ""

    for child in node.children:
        # Skip storage modifiers (static, inline, extern, etc.)
        if child.type == "declaration_specifiers":
            continue

        # Dig through pointer wrapping
        if child.type == "pointer_declarator":
            child = child.children[-1]

        # Match function_declarator and extract relevant pieces
        if child.type == "function_declarator":
            for grandchild in child.children:
                if grandchild.type == "identifier":
                    name = grandchild.text.decode()
                elif grandchild.type == "parameter_list":
                    raw = src_bytes[grandchild.start_byte:grandchild.end_byte].decode()
                    params = re.sub(r'\s+', ' ', raw).strip()

    return name, params

def default_callee_extractor(node: Node, src_bytes: bytes):
    fn_node = node.child_by_field_name("function")
    if fn_node and fn_node.type == "identifier":
        return src_bytes[fn_node.start_byte:fn_node.end_byte].decode().strip()
    return None

def extract_python_callee(node: Node, src_bytes: bytes):
    """
    Extracts the callee name from a Python 'call' node.
    Handles both simple identifiers and attribute chains (e.g., obj.method).
    """
    target = node.child_by_field_name("function")
    if not target:
        return None

    if target.type == "identifier":
        return src_bytes[target.start_byte:target.end_byte].decode().strip()

    elif target.type == "attribute":
        # Handle obj.method style
        parts = []
        def collect_identifiers(attr_node):
            for child in attr_node.children:
                if child.type == "identifier":
                    parts.append(src_bytes[child.start_byte:child.end_byte].decode().strip())
                elif child.type == "attribute":
                    collect_identifiers(child)
        collect_identifiers(target)
        return ".".join(parts) if parts else None

    return None

def get_function_signature_python(node: Node, src_bytes: bytes):
    name, params = None, ""

    for child in node.children:
        if child.type == "identifier" and node.child_by_field_name("name") == child:
            name = src_bytes[child.start_byte:child.end_byte].decode()

        elif child.type == "parameters":
            raw = src_bytes[child.start_byte:child.end_byte].decode()
            params = re.sub(r'\s+', ' ', raw).strip()

    return name, params

def extract_context_subgraph(G, center_func, depth):
    subgraph_nodes = set()
    for direction in [G.successors, G.predecessors]:
        frontier = {center_func}
        for _ in range(depth // 2):
            next_frontier = set()
            for node in frontier:
                next_frontier.update(direction(node))
            subgraph_nodes.update(next_frontier)
            frontier = next_frontier
    subgraph_nodes.add(center_func)
    return G.subgraph(subgraph_nodes)

LANGUAGE_HANDLERS = {
    "c": {
        "func_def_type": "function_definition",
        "body_type": "compound_statement",
        "call_type": "call_expression",
        "keywords": C_KEYWORDS,
        "signature_extractor": get_function_signature_c,
        "callee_extractor": extract_c_callee
    },
    "python": {
        "func_def_type": "function_definition",
        "body_type": "block",
        "call_type": "call",
        "keywords": PYTHON_KEYWORDS,
        "signature_extractor": get_function_signature_python,
        "callee_extractor": lambda node, src_bytes: extract_python_callee(node, src_bytes)
    }
    # Add more languages here
}

def extract_function_calls(tree: Tree, src_bytes: bytes, lang: str, filename: str):
    calls = []
    handler = LANGUAGE_HANDLERS.get(lang)
    if not handler:
        raise ValueError(f"Unsupported language: {lang}")

    def walk(node: Node):
        if node.type == handler["func_def_type"]:
            current_func, params = handler["signature_extractor"](node, src_bytes)
            if not current_func or current_func.strip() in handler["keywords"]:
                return

            body = next((child for child in node.children if child.type == handler["body_type"]), None)
            if not body:
                return

            params = re.sub(r'\s+', ' ', params).strip()
            func_key = f"{filename}::{current_func}"

            third_party = call_dict.setdefault("third_party", {})
            if current_func in third_party:
                incoming = third_party[current_func].get("called_by", [])
                call_dict[func_key] = {
                    'func_name': current_func,
                    'args': params,
                    'calls': [],
                    'defined_in': filename,
                    'incoming_calls': incoming
                }
                del third_party[current_func]
            else:
                update_callgraph(caller=current_func, params=params, filename=filename)

            walk_func_body(body, current_func)
        else:
            for child in node.children:
                walk(child)

    def walk_func_body(node: Node, current_func: str):
        for child in node.children:
            if child.type == handler["call_type"]:
                callee = handler.get("callee_extractor", default_callee_extractor)(child, src_bytes)
                if callee and callee not in handler["keywords"]:
                    calls.append((current_func, callee))
                    update_callgraph(caller=current_func, callee=callee, filename=filename)
            walk_func_body(child, current_func)

    walk(tree.root_node)
    return calls

def create_repograph(root, search=None, save_path='./'):
    ext_map = {".c": "c", ".cpp": "cpp", ".py": "python"}
    supported_languages = [".c", ".cpp", ".py"]
    
    graph = nx.DiGraph()
    call_dict.clear()  # Reset global state
    call_dict["third_party"] = defaultdict(lambda: {"called_by": []})

    # 1️⃣ Parse each file and populate call_dict
    for filepath in list_source_files(root, supported_languages):
        extension = os.path.splitext(filepath)[-1]
        if len(extension)==0:
            extension = guess_extension_from_shebang(file_path=filepath)
        if extension is not None:
            lang = ext_map.get(extension)
            parser = get_parser(lang)
            rel_path = filepath.replace(root + '/', '')
            #print(f'Parsing {rel_path}')
            with open(filepath, "r", encoding="utf-8", errors="ignore") as f:
                code = f.read()
            tree = parser.parse(code.encode("utf8"))
            try:
                extract_function_calls(tree, code.encode("utf8"), lang, filename=rel_path)
            except:
                print(f"Could not extract calls from {filepath}")

    # 2️⃣ Add known function definitions to the graph
    for func_id, meta in call_dict.items():
        if func_id == "third_party":
            continue
        graph.add_node(func_id, label=func_id.split("::")[-1], **meta)
        for callee_key in meta.get("calls", []):
            graph.add_edge(func_id, callee_key)

    # 3️⃣ Track third-party functions in graph
    third_party = call_dict.get("third_party", {})
    for callee, info in third_party.items():
        stub_id = f"external::{callee}"
        if not graph.has_node(stub_id):
            graph.add_node(
                stub_id,
                label=callee,
                func_name=callee,
                defined_in="external",
                calls=[],
                is_third_party=True,
            )
        for caller in info.get("called_by", []):
            if graph.has_node(caller):
                graph.add_edge(caller, stub_id)

    # 4️⃣ Annotate additional metadata for defined functions
    for func_id, meta in call_dict.items():
        if func_id == "third_party":
            continue

        file = meta.get("defined_in", "").lower()
        name = func_id.split("::")[-1].lower()

        meta["incoming_calls"] = list(graph.predecessors(func_id)) if func_id in graph else []
        meta["semantic_role"] = (
            "initializer" if name.startswith("init") or name.startswith("setup")
            else "handler" if name.startswith("handle") or name.endswith("handler")
            else "utility" if "util" in file or "helper" in file
            else "test" if "test" in file or name.startswith("test_")
            else "unspecified"
        )
        meta["is_test"] = "test" in file or name.startswith("test_")
        meta["call_depth"] = None
        meta["docstring"] = None
        meta["cyclomatic_complexity"] = None
        meta["lines_of_code"] = None
        meta["last_modified_by"] = None

    # 5️⃣ Write DOT callgraph
    nx.drawing.nx_pydot.write_dot(graph, os.path.join(save_path, "callgraph.dot"))

    # 6️⃣ Save callflow tree
    def print_call_tree(func, depth=0, visited=None):
        if visited is None:
            visited = set()
        if func in visited:
            return
        visited.add(func)
        callflow_file.write("  " * depth + func + "\n")
        for callee in graph.successors(func):
            print_call_tree(callee, depth + 1, visited)

    with open(os.path.join(save_path, "callflow.txt"), "w") as callflow_file:
        top_level_funcs = [node for node in graph.nodes if graph.in_degree(node) == 0]
        for func in sorted(top_level_funcs):
            print_call_tree(func, visited=set())

    # 7️⃣ Build metadata.json in new format
    defined_mappings = {}
    third_party_mappings = {}
    lookup = defaultdict(list)

    for fn_id, meta in call_dict.items():
        if fn_id == "third_party":
            continue
        shortname = fn_id.split("::")[-1]
        defined_mappings[fn_id] = meta
        lookup[shortname].append(fn_id)

    for shortname, third_meta in third_party.items():
        third_party_mappings[shortname] = {
            "name": shortname,
            "calls": [],
            "called_by": third_meta["called_by"],
            "defined_in": "external",
            "is_third_party": True,
        }
        if shortname not in lookup:
            lookup[shortname] = [shortname]

    metadata = {
        "lookup": dict(lookup),
        "defined_mappings": defined_mappings,
        "third_party_mappings": third_party_mappings,
    }

    with open(os.path.join(save_path, "metadata.json"), "w") as f:
        json.dump(metadata, f, indent=2)

    # 8️⃣ Save contextual subgraph if requested
    if search:
        if search in graph:
            ctx = extract_context_subgraph(graph, search, depth=4)
            dot_path = os.path.join(save_path, f"{search.replace('::', '_')}_context.dot")
            nx.drawing.nx_pydot.write_dot(ctx, dot_path)
            print(f"Contextual callgraph for '{search}' saved to: {dot_path}")
        else:
            print(f"Function '{search}' not found in graph.")
    
if __name__ == "__main__":
    if len(sys.argv) != 3:
        print("Usage: python repo_callflow_mapper_nx.py <repo_path> <language>")
    else:
        create_repograph(sys.argv[1], sys.argv[2], search=None)
        #main(sys.argv[1], sys.argv[2], search="tdpi_trl_is_hhe")
