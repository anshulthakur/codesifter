from grep_ast.main import enumerate_files
from grep_ast.grep_ast import TreeContext

from pathlib import Path
import pathspec
import traceback

def lookup_file(filename, pattern, options = None):

    grep_options = {"encoding": "utf-8",
                    "ignore-case": False,
                    }
    try:
        with open(filename, "r", encoding=grep_options.get("encoding")) as file:
            code = file.read()
    except UnicodeDecodeError:
        return

    try:
        tc = TreeContext(
            filename, code, color=False, verbose=False, line_number=False
        )
    except ValueError:
        return

    loi = tc.grep(pattern, grep_options.get("ignore_case"))
    if not loi:
        return

    tc.add_lines_of_interest(loi)
    tc.add_context()
    

    return tc.format()


def grep_ast(query: str, file_hint=None, repo_path="",) -> str | None:
    """
    Finds the use of the query across the codebase
    """
    gitignore = None
    if repo_path is not None:
        parent = Path(repo_path).resolve()
        potential_gitignore = parent / ".gitignore"
        if potential_gitignore.exists():
            gitignore = potential_gitignore
    
    if gitignore:
        with gitignore.open() as f:
            spec = pathspec.PathSpec.from_lines("gitwildmatch", f)
    else:
        spec = pathspec.PathSpec.from_lines("gitwildmatch", [])
    results = {}
    try:
        for fname in enumerate_files([parent], spec):
            matches = lookup_file(fname, query)
            if matches is not None:
                results.update({fname: matches})
        return {"query": query,
                "results": results}
    except:
        print("Error occured during grep operation")
        traceback.print_exc()
        return {"query": query,
                "results": None}
