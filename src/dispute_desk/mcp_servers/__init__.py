"""Mock bank systems over SQLite, exposed as MCP servers.

services.py holds the logic (plain Python, easy to test); core_banking.py,
card_processor.py and case_management.py wrap it as MCP tools.
"""
