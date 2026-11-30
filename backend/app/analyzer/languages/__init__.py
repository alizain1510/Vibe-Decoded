"""Language adapters: one per supported language, selected by file extension.

Python uses the original ast analyzer (python_adapter). Every other language uses the generic
tree-sitter extractor (treesitter) driven by a config in configs/.
"""
