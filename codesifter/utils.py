import os
import Enum 

import traceback


class Language(Enum):
    PYTHON = "python"
    JAVASCRIPT = "javascript"
    TYPESCRIPT = "typescript"
    JAVA = "java"
    CPP = "cpp"
    C = "c"
    HTML = "html"
    CSS = "css"
    PHP = "php"
    RUBY = "ruby"
    GO = "go"
    RUST = "rust"
    SWIFT = "swift"
    KOTLIN = "kotlin"
    C_SHARP = "c_sharp"
    OBJECTIVE_C = "objective_c"
    SCALA = "scala"
    PERL = "perl"
    LUA = "lua"
    R = "r"
    HASKELL = "haskell"
    UNKNOWN = "unknown"


def get_programming_language(file_extension: str) -> Language:
    """
    Maps a file extension to its corresponding programming language.

    Args:
        file_extension (str): The file extension to map, including the leading dot (e.g., '.py').

    Returns:
        Language: The corresponding Language enum value. If the file extension is not recognized,
        returns Language.UNKNOWN.

    Example:
        >>> get_programming_language('.py')
        <Language.PYTHON: 1>
        >>> get_programming_language('.txt')
        <Language.UNKNOWN: 0>
    """
    language_mapping = {
        ".py": Language.PYTHON,
        ".js": Language.JAVASCRIPT,
        ".jsx": Language.JAVASCRIPT,
        ".mjs": Language.JAVASCRIPT,
        ".cjs": Language.JAVASCRIPT,
        ".ts": Language.TYPESCRIPT,
        ".tsx": Language.TYPESCRIPT,
        ".java": Language.JAVA,
        ".kt": Language.KOTLIN,
        ".rs": Language.RUST,
        ".go": Language.GO,
        ".cpp": Language.CPP,
        ".c": Language.C,
        ".cs": Language.C_SHARP,
        ".hs": Language.HASKELL,
    }
    return language_mapping.get(file_extension, Language.UNKNOWN)


def get_file_extension(file_name: str) -> str:
    """
    Return the file extension of a given filename.

    Args:
        file_name (str): The name of the file, including its extension.

    Returns:
        str: The file extension, including the leading dot (e.g., '.txt').
    """
    return os.path.splitext(file_name)[-1]

def guess_extension_from_shebang(file_path = None, file_content=None):
    """
    Reads the shebang line of a file and guesses the programming language script's unsaid extension.

    Args:
        file_path (str): Path to the file.

    Returns:
        str: Guessed programming language or a message if it cannot be determined.
    """
    try:
        if file_path is not None:
            with open(file_path, 'r') as file:
                first_line = file.readline().strip()
        else:
            first_line = file_content.splitlines()[0].strip()
        
        print(first_line)
        if not first_line.startswith("#!"):
            return None
        
        # Map common shebang patterns to programming languages
        shebang_map = {
            "python": ".py",
            "perl": ".pl",
            "ruby": ".rb",
            "node": ".js",
            "java": ".java",
        }
        
        # Extract the interpreter from the shebang
        interpreter = first_line.split('/')[-1]

        #print(interpreter)
        
        for key, extension in shebang_map.items():
            if key in interpreter.lower():
                return extension
        
        return None
    
    except Exception as e:
        traceback.print_exc()
        return None
