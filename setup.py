from setuptools import setup, find_packages

setup(
    name="codesifter",
    version="0.1.0",
    author="Anshul Thakur",
    author_email="anshulthakur@rediffmail.com",
    description="Tools to sift through code to extract information",
    long_description=open("README.md").read(),
    long_description_content_type="text/markdown",
    url="https://gl-srsw.cdot.in/insight/codesifter",
    packages=find_packages(),
    classifiers=[
        "Programming Language :: Python :: 3",
        "License :: OSI Approved :: MIT License",
        "Operating System :: OS Independent",
    ],
    python_requires=">=3.10",  # Minimum Python version requirement
    install_requires=[  # List dependencies here
        "GitPython",
        "tree-sitter",
        "tree-sitter-language-pack",
        "networkx",
        "pydot",
        "pathspec",
        "git+https://github.com/paul-gauthier/grep-ast.git",
    ],
)
